import socket
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.core.config import load_config
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.explorer import ExplorerService
from quorum.web.app import create_app
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store


@pytest.fixture
def browser_app(explorer_store):
    manifest = EngineExperiments(explorer_store).execute(load_config(Path("configs/toy.yaml")), [0])
    app = create_app(ExplorerService(explorer_store), TOKEN)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("Test HTTP server did not start")
        time.sleep(.02)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1100})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{port}")
            yield page, manifest, errors
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        listener.close()
        assert not thread.is_alive()


def login(page):
    page.get_by_label("Explorer access token").fill(TOKEN)
    page.get_by_role("button", name="Connect to workspace").click()
    expect(page.locator("#runs tr")).to_have_count(2)


def test_real_engine_browser_discovery_details_and_download(browser_app, request):
    page, manifest, errors = browser_app
    login(page)
    page.get_by_role("button", name="seed0-control", exact=True).click()
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#metrics")).to_contain_text("balance_a")
    expect(page.locator("#lineage")).to_contain_text("Root run")
    with page.expect_download() as download:
        page.locator("#artifacts .artifact-row").filter(has_text="result.json").get_by_role("button", name="Download").click()
    assert download.value.suggested_filename == "result.json"
    page.get_by_label("Run name", exact=True).fill("held")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.locator("#runs tr")).to_have_count(1)
    expect(page.locator("#runs")).to_contain_text("seed0-held")
    page.get_by_label("Run name", exact=True).fill("does-not-exist")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.locator("#empty")).to_be_visible()
    page.get_by_label("Run name", exact=True).fill("")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.locator("#runs tr")).to_have_count(2)
    page.evaluate("""() => { const buttons = [...document.querySelectorAll('#runs button')]; buttons.find(b => b.textContent === 'seed0-control').click(); buttons.find(b => b.textContent === 'seed0-held').click(); }""")
    expect(page.locator("#run-title")).to_have_text("seed0-held")
    page.get_by_role("button", name="seed0-control", exact=True).click()
    expect(page.locator("#detail")).to_be_visible()
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path=f"data/ui-evidence/phase3-{request.node.callspec.id}.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=f"data/ui-evidence/phase3-mobile-{request.node.callspec.id}.png", full_page=True)
    assert errors == []


def test_browser_authentication_and_stale_view(browser_app, explorer_store):
    from quorum.storage.models import Experiment, Run
    page, manifest, errors = browser_app
    page.get_by_label("Explorer access token").fill("incorrect")
    page.get_by_role("button", name="Connect to workspace").click()
    expect(page.locator("#login-error")).to_contain_text("Authentication required")
    login(page)
    page.get_by_role("button", name="seed0-control", exact=True).click()
    expect(page.locator("#detail")).to_be_visible()
    explorer_store.create_experiment(Experiment(name="Concurrent experiment", scenario="toy"), key="concurrent")
    page.locator("#artifacts button").first.click()
    expect(page.locator("#notice")).to_contain_text("refresh")
    expect(page.locator("#detail")).to_be_hidden()
    page.get_by_role("button", name="Refresh", exact=True).click()
    expect(page.locator("#runs tr")).to_have_count(2)
    original = explorer_store.get_run(manifest["runs"][0]["run_id"])
    hostile = '<img src=x onerror="window.injected=true">'
    explorer_store.create_run(Run(experiment_id=original["experiment_id"], episode_id=original["episode_id"], arm="xss", name=hostile), key="hostile-name")
    page.get_by_role("button", name="Refresh", exact=True).click()
    expect(page.locator("#runs tr")).to_have_count(3)
    expect(page.get_by_role("button", name=hostile, exact=True)).to_be_visible()
    assert page.evaluate("window.injected === undefined")
    assert page.locator("#runs img").count() == 0
    page.get_by_role("button", name="Disconnect", exact=True).click()
    expect(page.locator("#login")).to_be_visible()
    assert errors == []
