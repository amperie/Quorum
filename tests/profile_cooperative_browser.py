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
            if verify:
                started = time.perf_counter()
                page.get_by_role("button", name="Agents & spaces", exact=True).click()
                expect(page.locator(".agents-spaces svg")).to_be_visible()
                timings["topology_seconds"] = time.perf_counter() - started
                page.get_by_role("button", name="Trace recorded event paths").click()
                expect(page.locator('.message-dot').first).to_be_visible()
                timings['information_first_page_seconds'] = time.perf_counter() - started
                page.get_by_role('button', name='Agent shortest', exact=True).click()
                expect(page.locator('.access-edge')).to_have_count(2)
                assert all(text.startswith('shortest ·') for text in page.locator('.access-edge title').all_text_contents())
                expect(page.get_by_role('button', name='Agent coordinator', exact=True)).to_have_class('topology-node dim')
                page.get_by_role('button', name='Space task', exact=True).click()
                expect(page.locator('.access-edge')).to_have_count(5)
                page.get_by_role('button', name='Clear activity filter', exact=True).click()
                expect(page.locator('.access-edge')).to_have_count(15)
                page.get_by_role("button", name="Space worker_earliest", exact=True).click()
                expect(page.locator('.access-edge')).to_have_count(2)
                expect(page.locator(".topology-detail")).to_contain_text("Readers: coordinator, earliest")
                expect(page.locator(".topology-detail")).to_contain_text("Writers: None")
                expect(page.locator('.message-dot').first).to_be_visible()
                page.get_by_label('Information stage', exact=True).select_option('published')
                publication = page.locator('[data-event-type="core.space_projected"] .message-dot.published').first
                expect(publication).to_be_visible()
                started = time.perf_counter()
                publication.click()
                expect(page.locator('.space-message-detail')).to_contain_text('What the message says')
                expect(page.locator('.space-message-detail')).to_contain_text('Message contents')
                expect(page.locator('.space-message-detail details[open]')).to_have_count(0)
                page.locator('.space-message-detail').get_by_text('Message contents', exact=True).click()
                expect(page.locator('.space-message-detail .event-evidence[open] pre').first).to_contain_text('round')
                page.locator('.space-message-detail').get_by_text('Message contents', exact=True).click()
                expect(page.locator('.event-graph-focus')).to_contain_text('System → space')
                expect(page.get_by_role('img', name='System publication source')).to_be_visible()
                expect(page.locator('.system-publication-edge')).to_have_count(1)
                expect(page.locator('.system-publication-edge title')).to_have_text('System → worker_earliest · published')
                expect(page.locator('.event-route')).to_have_count(0)
                expect(page.locator('.space-message-detail')).to_contain_text('Message published')
                expect(page.locator('.access-edge')).to_have_count(0)
                timings['information_detail_seconds'] = time.perf_counter() - started
                page.screenshot(path=str(output / 'message-detail.png'), full_page=True)
                page.get_by_role('button', name='Close message details', exact=True).click()
                expect(page.locator('.event-graph-focus')).to_have_count(0)
                expect(page.locator('.access-edge')).to_have_count(2)
                expect(publication).to_be_focused()
                expect(page.locator('.system-publication-edge')).to_have_count(0)
                candidate = page.locator('[data-event-type="core.space_projected"]').filter(has_text='Candidate from earliest').first
                candidate.locator('.message-dot').click()
                expect(page.locator('.system-trigger-edge title')).to_have_text('earliest → System · recorded triggering action')
                expect(page.get_by_role('button', name='Agent earliest', exact=True)).to_have_class('topology-node')
                page.set_viewport_size({'width':390,'height':900})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                page.screenshot(path=str(output / 'system-publication-mobile.png'), full_page=True)
                page.set_viewport_size({'width':1440,'height':1000})
                page.get_by_role('button', name='Close message details', exact=True).click()
                page.get_by_label('Information stage', exact=True).select_option('delivered')
                expect(page.locator('.message-dot.delivered').first).to_be_visible()
                page.locator('.message-dot.delivered').first.click()
                expect(page.locator('.event-graph-focus')).to_contain_text('Arrows show recorded delivery recipients')
                expect(page.locator('.access-edge')).to_have_count(2)
                assert all('received' in title for title in page.locator('.access-edge title').all_text_contents())
                expect(page.get_by_role('button', name='Agent critic', exact=True)).to_have_class('topology-node dim')
                activity_reads = sum('/activity?' in url for url in requests)
                page.get_by_role('button', name='Clear event highlight', exact=True).click()
                expect(page.locator('.event-graph-focus')).to_have_count(0)
                expect(page.locator('.space-message-detail')).to_be_visible()
                assert sum('/activity?' in url for url in requests) == activity_reads
                page.get_by_role('button', name='Close message details', exact=True).click()
                page.locator('.space-flow nav').get_by_role('button', name='Task round 2', exact=True).click()
                expect(page.locator('.round-messages')).to_contain_text('Task round 2')
                page.screenshot(path=str(output / "agents-spaces.png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(output / 'agents-spaces-mobile.png'), full_page=True)
                page.set_viewport_size({"width": 1440, "height": 1000})
            started = time.perf_counter()
            page.get_by_role("button", name="Timeline & decisions", exact=True).click()
            expect(page.locator(".run-activity .activity-feed button").first).to_be_visible(timeout=20000)
            timings["timeline_seconds"] = time.perf_counter() - started
            page.screenshot(path=str(output / "timeline.png"), full_page=True)
            if verify:
                assert not any("/metric-series?" in url for url in requests)
                expect(page.get_by_label("Timeline axis")).to_have_value("steps")
                expect(page.locator(".task-round-groups")).to_contain_text("12 recorded decision rounds · 2 task rounds")
                expect(page.locator(".run-activity .unified-timeline")).to_contain_text("Round 1")
                expect(page.locator(".timeline-map, .timeline-callout")).to_have_count(0)
                page.get_by_role("button", name="Task round 2", exact=True).click()
                expect(page.locator(".range-scope")).to_contain_text("Selected window")
                expect(page.locator(".run-activity")).to_have_attribute("aria-busy", "false")
                selected = page.evaluate("[quorum.state.page.overview.start_us,quorum.state.page.overview.end_us]")
                page.get_by_label("Timeline axis").select_option("time")
                expect(page.get_by_label("Overview from · seconds")).to_be_visible()
                expect(page.locator(".run-activity")).to_have_attribute("aria-busy", "false")
                assert page.evaluate("[quorum.state.page.overview.start_us,quorum.state.page.overview.end_us]") == selected
                page.get_by_label("Timeline axis").select_option("steps")
                expect(page.get_by_label("Overview from · round")).to_be_visible()
                expect(page.locator(".run-activity")).to_have_attribute("aria-busy", "false")
                assert page.evaluate("[quorum.state.page.overview.start_us,quorum.state.page.overview.end_us]") == selected
                page.get_by_role("button", name="Full run", exact=True).click()
                expect(page.locator(".range-scope")).to_contain_text("Full run")
                expect(page.locator(".run-activity")).to_have_attribute("aria-busy", "false")
                started = time.perf_counter()
                page.locator(".category-bubbles").get_by_role("button", name=re.compile(r"^Evaluation")).click()
                expect(page.locator(".run-activity .activity-feed")).to_contain_text("Independent evaluation")
                expect(page.locator(".run-activity .activity-feed > li")).to_have_count(2)
                expect(page.locator(".run-activity")).to_have_attribute("aria-busy", "false")
                timings["filter_seconds"] = time.perf_counter() - started
                marker = page.locator(".run-activity .timeline-event-marker").first
                marker.focus()
                expect(marker).to_be_focused()
                expect(page.locator(".run-activity .timeline-active")).to_have_count(1)
                assert page.locator(".run-activity .timeline-event-marker").count() <= 50
                page.locator(".run-activity .activity-feed").screenshot(path=str(output / "unified-timeline.png"))
                page.set_viewport_size({"width": 390, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.set_viewport_size({"width": 1440, "height": 1000})
                marker.press("Enter")
                summary = page.locator(".run-activity .activity-card > button:not(.timeline-event-marker)").first
                expect(summary).to_be_focused()
                expect(page.locator(".run-activity .activity-panel")).to_be_visible()
            page.get_by_role("button", name="Charts", exact=True).click()
            if verify:
                page.get_by_role("button", name="Show recorded charts", exact=True).click()
                expect(page.locator(".run-charts svg").first).to_be_visible(timeout=20000)
                expect(page.locator(".run-charts svg").first).to_contain_text("Round 1")
                expect(page.locator(".run-charts svg").first).to_contain_text("Task round 2")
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
