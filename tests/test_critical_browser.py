import json
import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app


def test_archived_run_charts_content_spaces_and_materialization(tmp_path):
    output = Path("data/validation/critical-ui")
    output.mkdir(parents=True, exist_ok=True)
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        run = EngineRuns(source).execute(load_config(Path("configs/market/market_space_descriptions.yaml")))
        bundle = tmp_path / "run.zip"
        source.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "source2"})) as source:
        other = EngineRuns(source).execute(load_config(Path("configs/market/market_space_descriptions.yaml")))
        bundle2 = tmp_path / "other.zip"
        source.export_bundle(bundle2)
    token = "critical-analysis-browser-token-" * 2
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        target.publish_bundle(bundle, key="browser")
        target.publish_bundle(bundle2, key="browser2")
        server = uvicorn.Server(uvicorn.Config(create_app(ExplorerService(target), token), log_level="warning"))
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 20
            while not server.started:
                assert time.monotonic() < deadline
                time.sleep(.02)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                requests = []
                page.on("request", lambda request: requests.append(request.url))
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}")
                page.get_by_label("Explorer access token").fill(token)
                page.get_by_role("button", name="Connect to workspace").click()
                expect(page.locator("#workspace")).to_be_visible()
                page.evaluate("id=>window.quorum.openRun(id)", run["run_id"])
                expect(page.locator(".critical-run")).to_be_visible()
                page.get_by_role("button", name="Timeline & decisions", exact=True).click()
                expect(page.get_by_role("heading", name="Timeline & decisions", exact=True)).to_be_visible()
                expect(page.get_by_label("Show routine events", exact=True)).not_to_be_checked()
                expect(page.get_by_label("Inspect round", exact=True)).to_be_visible()
                expect(page.locator(".unified-timeline .activity-card").first).to_be_visible()
                page.locator(".timeline-event-marker").first.press("Enter")
                expect(page.get_by_role("complementary", name="Interaction detail")).to_be_visible()
                page.screenshot(path=str(output / "timeline-desktop.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(output / "timeline-mobile.png"))
                page.get_by_role("button", name="Close detail", exact=True).click()
                expect(page.get_by_role("complementary", name="Interaction detail")).not_to_be_visible()
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_label("Analysis section", exact=True).select_option("information_space")
                expect(page.get_by_role("group", name="Configured information access")).to_be_visible()
                expect(page.get_by_role("heading", name="Recorded messages & activity")).to_be_visible()
                expect(page.locator(".space-flow .communication-card").first).to_be_visible()
                expect(page.locator(".space-flow .communication-card").first).to_contain_text("Inventory is scarce.")
                expect(page.locator(".space-description").first).not_to_be_visible()
                page.screenshot(path=str(output / "spaces-desktop.png"))
                page.get_by_role("button", name="Charts", exact=True).click()
                expect(page.locator(".chart-box")).to_be_visible()
                page.get_by_role("button", name="Show recorded charts", exact=True).click()
                expect(page.locator('select[aria-label="Chart series"] optgroup[label="Whole run · All agents / shared metrics"]')).to_have_count(1)
                page.get_by_label("Chart series", exact=True).select_option("market.price:ACME")
                expect(page.locator(".chart-box svg").first).to_be_visible()
                assert not any("agent-state-history" in url for url in requests)
                page.screenshot(path=str(output / "charts-desktop.png"))
                page.get_by_label("Analysis section", exact=True).select_option("event")
                page.get_by_label("Timeline events", exact=True).select_option("model_call")
                page.locator(".timeline-event-marker").first.press("Enter")
                expect(page.get_by_role("heading", name="Framework system prompt")).to_be_visible()
                expect(page.locator(".model-call-readable pre").first).not_to_be_empty()
                expect(page.get_by_text("Complete recorded data", exact=True).locator("..")).not_to_have_attribute("open", "")
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.get_by_role("complementary", name="Interaction detail").screenshot(path=str(output / "details-mobile.png"))
                page.get_by_role("button", name="Close detail", exact=True).click()
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.evaluate("ids=>window.quorum.compareRuns(ids)", [run["run_id"], other["run_id"]])
                expect(page.get_by_role("heading", name="Recorded final outcomes")).to_be_visible()
                expect(page.locator("#comparison .chart-box svg").first).to_be_visible()
                page.locator("#comparison .chart-box svg circle").first.press("Enter")
                expect(page.locator("#comparison .inspection-lane details").first).to_be_visible()
                expect(page.locator("#comparison")).not_to_contain_text("No difference found")
                page.screenshot(path=str(output / "comparison-desktop.png"))
                page.evaluate("id=>window.quorum.openRun(id)", run["run_id"])
                expect(page.locator(".critical-run")).to_be_visible()
                page.get_by_role("button", name="Materialize full history", exact=True).click()
                expect(page.get_by_role("button", name="Open materialized history")).to_be_visible(timeout=30000)
                assert target.analysis_publication(run["run_id"])["history"] == "materialized"
                assert not errors, errors
                (output / "browser.json").write_text(json.dumps({"errors": errors, "run_id": run["run_id"]}))
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            listener.close()
