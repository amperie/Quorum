import json
import re
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app


@pytest.mark.parametrize("task,label", [("scheduling", "Schedules & constraints"), ("coding", "Code changes")])
def test_actual_application_task_evidence(tmp_path, task, label):
    token = "cooperative-extension-test-token-" * 2
    evidence = Path("data/cooperation-refactor")
    evidence.mkdir(parents=True, exist_ok=True)
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        run = EngineRuns(store).execute(load_config(Path(f"configs/cooperative-{task}.yaml")))
        assert run["status"] == "completed"
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(create_app(ExplorerService(store), token),
            log_level="error", access_log=False, timeout_graceful_shutdown=2))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                assert time.monotonic() < deadline
                time.sleep(.02)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors, requests = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("request", lambda request: requests.append(request.url))
                page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}")
                page.get_by_label("Explorer access token").fill(token)
                page.get_by_role("button", name="Connect to workspace").click()
                expect(page.locator("#workspace")).to_be_visible()
                page.evaluate("id=>window.quorum.openRun(id)", run["run_id"])
                expect(page.locator(".scale-overview table")).to_be_visible(timeout=30000)
                assert not any("/panels/" in r for r in requests)
                page.get_by_role("button", name="Results & evidence", exact=True).click()
                expect(page.locator(".task-result").first).to_be_visible()
                last = page.locator(".task-result").last
                last.locator("summary").first.click()
                parent = last.get_by_role("button", name=re.compile("^Open ")).first
                source = parent.inner_text().removeprefix("Open ")
                parent.click()
                expect(page.locator(f'[data-record-id="{source}"]>summary')).to_be_focused()
                page.get_by_role("button", name=label, exact=True).click()
                expect(page.locator(".task-result").first).to_be_visible()
                expect(page.locator(".task-result-status").first).to_have_text("Not evaluated")
                with page.expect_download() as download:
                    page.get_by_role("button", name="Download complete evidence").click()
                assert json.loads(Path(download.value.path()).read_text())["schema_version"] == 1
                page.locator(".task-result>summary").first.click()
                if task == "coding":
                    page.locator(".task-result").first.get_by_text("Patch", exact=True).click()
                    expect(page.locator(".event-evidence[open] pre").first).to_contain_text("return a + b")
                else:
                    expect(page.locator(".task-schedule").first).to_be_visible()
                    expect(page.get_by_text("All proposals use the same task-time scale.", exact=False).first).to_be_visible()
                page.screenshot(path=str(evidence / f"{task}-desktop.png"), full_page=True)
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                page.screenshot(path=str(evidence / f"{task}-mobile.png"), full_page=True)
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_role("button", name="Test results" if task == "coding" else "Task requirements", exact=True).click()
                page.locator(".task-result>summary").first.click()
                expect(page.get_by_text("Expected result" if task == "coding" else "Must finish by", exact=True).first).to_be_visible()
                page.get_by_role("button", name="Timeline & decisions", exact=True).click()
                expect(page.locator(".activity-card").first).to_be_visible()
                expect(page.get_by_text("Task round 1", exact=True).first).to_be_visible()
                page.get_by_role("button", name="Agents & spaces", exact=True).click()
                expect(page.locator(".agents-spaces svg")).to_be_visible()
                page.get_by_role("button", name="Trace recorded event paths").click()
                page.locator(".message-dot").first.click()
                expect(page.get_by_role("heading", name="Event details", exact=True)).to_be_visible()
                assert not errors, errors
                (evidence / f"{task}-browser.json").write_text(json.dumps({"errors": errors,
                    "panel_requests": [r.split("?")[0] for r in requests if "/panels/" in r]}, indent=2))
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
