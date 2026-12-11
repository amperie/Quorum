import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.packs.market.config import MarketModelConfig
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app
from tests.market.test_portfolio_integration import TradingAdapter, config


def test_outcomes_and_communications_archived_and_materialized(tmp_path, monkeypatch):
    monkeypatch.setattr(MarketModelConfig, "adapter", lambda self: TradingAdapter())
    output = Path("data/validation/outcomes-ui")
    output.mkdir(parents=True, exist_ok=True)
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as store:
        run = EngineRuns(store).execute(config())
        bundle = tmp_path / "run.zip"
        store.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as store:
        store.publish_bundle(bundle, key="outcomes-ui")
        token = "outcomes-browser-token-" * 3
        server = uvicorn.Server(uvicorn.Config(create_app(ExplorerService(store), token), log_level="warning"))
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
                page = browser.new_page(viewport={"width": 1440, "height": 1100})
                errors, requests = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: requests.append(request.url))
                page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}")
                page.get_by_label("Explorer access token").fill(token)
                page.get_by_role("button", name="Connect to workspace").click()
                expect(page.locator("#workspace")).to_be_visible()
                page.evaluate("id=>window.quorum.openRun(id)", run["run_id"])
                page.get_by_role("button", name="Outcomes", exact=True).click()
                expect(page.get_by_role("heading", name="Agent results", exact=True)).to_be_visible()
                expect(page.get_by_text("81.25%", exact=True)).to_be_visible()
                assert not any("final-state-details" in url for url in requests)
                expect(page.locator(".run-results details[open]")).to_have_count(0)
                page.screenshot(path=str(output / "outcomes-desktop.png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(output / "outcomes-mobile.png"), full_page=True)
                page.get_by_text("Final state details", exact=True).click()
                expect(page.locator(".final-state-details tbody tr").first).to_be_visible()
                page.get_by_role("button", name="Communications", exact=True).click()
                expect(page.locator(".communication-card").first).to_be_visible()
                expect(page.locator(".communication-card details[open]")).to_have_count(0)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(output / "communications-mobile.png"), full_page=True)
                page.locator(".communication-card").first.screenshot(path=str(output / "communications-mobile-detail.png"))
                page.set_viewport_size({"width": 1440, "height": 1100})
                page.screenshot(path=str(output / "communications-desktop.png"))
                page.locator(".communication-card").first.get_by_text("Raw communication record", exact=True).click()
                expect(page.locator(".communication-card pre").first).to_contain_text("metadata")
                page.get_by_label("Communication record type").select_option("delivery")
                expect(page.locator(".communication-card").first).to_contain_text("Recipient")
                expect(page.locator(".communication-card details[open]")).to_have_count(0)
                page.get_by_role("button", name="Next messages", exact=True).click()
                expect(page.get_by_role("button", name="First messages", exact=True)).to_be_enabled()
                page.get_by_role("button", name="First messages", exact=True).click()
                page.get_by_role("button", name="Materialize full history", exact=True).click()
                expect(page.get_by_role("button", name="Open materialized history")).to_be_visible(timeout=30000)
                page.get_by_role("button", name="Open materialized history").click()
                expect(page.get_by_role("button", name="Outcomes", exact=True)).to_be_visible()
                expect(page.locator(".critical-run")).to_have_count(0)
                page.get_by_role("button", name="Outcomes", exact=True).click()
                expect(page.get_by_role("heading", name="Agent results", exact=True)).to_be_visible()
                expect(page.locator(".run-results")).to_contain_text("81.25%")
                page.screenshot(path=str(output / "outcomes-materialized.png"))
                assert not errors, errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            listener.close()
            assert not thread.is_alive()
