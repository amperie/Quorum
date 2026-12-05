"""Inspect an existing cooperative file store through the real explorer UI."""
import argparse
import json
import re
import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app

TOKEN = "cooperative-local-audit-token-" * 2


def inspect(store, run_id, output, *, verify=False):
    output.mkdir(parents=True, exist_ok=True)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(create_app(ExplorerService(store), TOKEN),
        log_level="error", access_log=False, timeout_graceful_shutdown=2))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    try:
        while not server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("server startup timed out")
            time.sleep(.02)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            errors, timings, requests = [], {}, []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: requests.append(request.url))
            page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}")
            page.get_by_label("Explorer access token").fill(TOKEN)
            page.get_by_role("button", name="Connect to workspace").click()
            expect(page.locator("#workspace")).to_be_visible()
            started = time.perf_counter()
            page.evaluate("id => window.quorum.openRun(id)", run_id)
            expect(page.locator(".scale-overview table")).to_be_visible(timeout=30000)
            timings["open_run_seconds"] = time.perf_counter() - started
            page.screenshot(path=str(output / "overview.png"), full_page=True)
            started = time.perf_counter()
            page.get_by_role("button", name="Timeline & decisions", exact=True).click()
            expect(page.locator(".run-activity .activity-feed button").first).to_be_visible(timeout=20000)
            timings["timeline_seconds"] = time.perf_counter() - started
            page.screenshot(path=str(output / "timeline.png"), full_page=True)
            if verify:
                assert not any("/metric-series?" in url for url in requests)
                cluster = page.locator('.run-activity .timeline-marker')
                for marker_index in range(cluster.count()):
                    marker = cluster.nth(marker_index)
                    if not marker.get_attribute("aria-label").startswith("1 event "):
                        marker.click()
                        choices = page.get_by_label("Events at this marker")
                        expect(choices).to_be_focused()
                        choices.select_option(index=1)
                        expect(page.get_by_label("Events at this marker")).to_be_focused()
                        page.get_by_label("Events at this marker").press("Escape")
                        expect(page.locator(".run-activity .timeline-callout")).to_be_hidden()
                        expect(marker).to_be_focused()
                        marker.press("Enter")
                        page.get_by_role("button", name="Inspect recorded evidence").click()
                        expect(page.locator(".run-activity .activity-panel")).to_be_visible()
                        break
                else:
                    raise AssertionError("Expected a dense cluster in the demo timeline")
                started = time.perf_counter()
                page.locator(".category-bubbles").get_by_role("button", name=re.compile(r"^Evaluation")).click()
                expect(page.locator(".run-activity .activity-feed")).to_contain_text("Independent evaluation")
                expect(page.locator(".run-activity .activity-feed > li")).to_have_count(2)
                expect(page.locator(".run-activity")).to_have_attribute("aria-busy", "false")
                timings["filter_seconds"] = time.perf_counter() - started
                marker = page.locator(".run-activity .timeline-marker").first
                marker.focus()
                expect(marker).to_be_focused()
                expect(page.locator(".run-activity .timeline-callout")).to_be_visible()
                assert page.locator(".run-activity .timeline-marker").count() <= 20
                page.locator(".run-activity .timeline-map").screenshot(path=str(output / "progress-map.png"))
                page.set_viewport_size({"width": 390, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.set_viewport_size({"width": 1440, "height": 1000})
                marker.press("Enter")
                page.locator(".run-activity .activity-feed button").first.click()
                expect(page.locator(".run-activity .activity-panel")).to_be_visible()
            page.get_by_role("button", name="Charts", exact=True).click()
            if verify:
                page.get_by_role("button", name="Show recorded charts", exact=True).click()
                expect(page.locator(".run-charts svg").first).to_be_visible(timeout=20000)
            page.screenshot(path=str(output / "charts.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 900})
            page.screenshot(path=str(output / "mobile.png"), full_page=True)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            assert not errors, errors
            browser.close()
            (output / "browser.json").write_text(json.dumps({"timings": timings, "errors": errors}, indent=2))
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        listener.close()
        assert not thread.is_alive()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    with create_backend(StorageConfig(file={"root": args.store})) as store:
        inspect(store, args.run, args.output, verify=args.verify)


if __name__ == "__main__":
    main()
