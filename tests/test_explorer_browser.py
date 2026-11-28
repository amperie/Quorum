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
from tests.test_explorer_storage import explorer_store as explorer_store

# Real backend requests include filesystem locking and remote artifact reads.
expect.set_options(timeout=20000)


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


def test_experiment_explanation_uses_actual_metrics_and_handles_stale_evidence(browser_app, explorer_store):
    from quorum.storage.models import Experiment
    from tests.test_story_api import stored_story
    page, manifest, errors = browser_app
    login(page)
    experiment, runs = stored_story(explorer_store)
    page.get_by_role("button", name="Refresh", exact=True).click()
    page.locator(f'#experiments button[data-id="{experiment.id}"]').click()
    story = page.locator("#story")
    expect(story).to_be_visible()
    expect(story).to_contain_text("6 cents higher")
    expect(story).to_contain_text("4 cents lower")
    expect(story).to_contain_text("3/5 conditions")
    expect(story).to_contain_text("No run for this condition")
    expect(story).to_contain_text("Not verified by this summary")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path="data/ui-evidence/actual-experiment-story.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path="data/ui-evidence/actual-experiment-story-mobile.png", full_page=True)
    story.get_by_role("button", name="Evidence & technical details", exact=True).click()
    expect(story).to_contain_text("Recorded evidence, not an inferred narrative")
    explorer_store.create_experiment(Experiment(name="concurrent", scenario="toy"), key="story-change")
    story.get_by_role("button", name="Read source metrics").first.click()
    expect(page.locator("#notice")).to_contain_text("refresh")
    expect(story).to_be_hidden()
    assert errors == []


def test_non_e1_experiment_has_no_fabricated_summary(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.locator("#experiments button").first.click()
    expect(page.locator("#story")).to_contain_text("Scenario-specific explanation unavailable")
    expect(page.locator("#story")).not_to_contain_text("cents higher")
    page.get_by_role("button", name="All runs", exact=False).click()
    expect(page.locator("#story")).to_be_hidden()
    assert errors == []


def test_experiment_timeline_uses_recorded_branches_and_event_boundaries(browser_app, explorer_store):
    from quorum.storage.models import Checkpoint, Run
    from tests.storage_contract import artifact, commit, seed
    page, manifest, errors = browser_app
    login(page)
    experiment, episode, parent = seed(explorer_store, name="Timeline parent", horizon=10,
                                       capabilities_json={"checkpoint": True})
    batch, _ = commit(explorer_store, parent)
    checkpoint_artifact = artifact(explorer_store, parent, "checkpoint", b'{"schema_version":1,"artifacts":[]}', kind="checkpoint_manifest")
    checkpoint = Checkpoint(run_id=parent.id, commit_seq=1, sim_time_us=1, state_hash=batch.state_hash,
        manifest_artifact_id=checkpoint_artifact.id, capabilities_json={"fork": True})
    explorer_store.register_checkpoint(checkpoint, key="timeline-checkpoint")
    child = Run(experiment_id=experiment.id, episode_id=episode.id, name="Timeline child", horizon=10)
    explorer_store.create_child_run(child, checkpoint.id, {}, key="timeline-child")
    commit(explorer_store, parent, 2)
    page.get_by_role("button", name="Refresh", exact=True).click()
    page.locator(f'#experiments button[data-id="{experiment.id}"]').click()
    story = page.locator("#story")
    story.get_by_role("button", name="What happened", exact=True).click()
    expect(story.get_by_role("group", name="Recorded experiment event lanes")).to_be_visible()
    expect(story.locator('path[aria-label="Recorded branch at 1 μs through parent commit 1"]')).to_have_count(1)
    inherited = story.get_by_role("button", name="1 μs · tick · #1 · inherited", exact=True)
    panel = story.locator("details").filter(has=page.get_by_text("Timeline child ·", exact=False)).first
    panel.locator(":scope > summary").click()
    expect(inherited).to_be_visible()
    page.screenshot(path="data/ui-evidence/actual-experiment-timeline.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path="data/ui-evidence/actual-experiment-timeline-mobile.png", full_page=True)
    inherited.click()
    expect(story).to_contain_text("inherited from parent")
    expect(panel).not_to_contain_text("2 μs")
    story.get_by_role("button", name="Inspect state / agent view at this event", exact=True).click()
    expect(page.locator("#inspection-mount")).to_contain_text("exact source commit")
    page.get_by_label("Timeline start (μs)").fill("2")
    page.get_by_label("Timeline end (μs)").fill("1")
    story.get_by_role("button", name="Apply timeline window", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("start no later than end")
    assert errors == []


def test_large_recorded_state_is_lazy_and_paged(browser_app):
    page, manifest, errors = browser_app

    def large_state(route):
        response = route.fetch()
        body = response.json()
        for row in body["data"]:
            row.update(availability="available", state={
                "history": [{"value": i, "payload": "x" * 100} for i in range(10000)],
                "long_text": "<img src=x onerror=window.injected=true>" + "x" * 500000,
            })
        route.fulfill(response=response, json=body)

    page.route("**/inspection", large_state)
    login(page)
    page.evaluate("() => window.quorum.openRun(window.quorum.state.runs.find(r => r.name === 'seed0-control').id)")
    state = page.locator("details").filter(has=page.get_by_text("Recorded state / view", exact=True))
    expect(state.locator(":scope > .json-tree")).to_be_empty()
    state.locator(":scope > summary").click()
    history = state.locator("details").filter(has=page.get_by_text("history · Array (10,000)", exact=True))
    history.locator(":scope > summary").click()
    expect(history).to_contain_text("showing 1–50")
    assert history.locator("details").count() == 50
    history.get_by_role("button", name="Next 50 entries", exact=True).click()
    expect(history).to_contain_text("showing 51–100")
    assert history.locator("details").count() == 50
    history.get_by_role("button", name="Previous 50 entries", exact=True).click()
    expect(history).to_contain_text("showing 1–50")
    text = state.locator("details").filter(has=page.get_by_text("long_text · string", exact=True))
    text.locator(":scope > summary").click()
    assert len(text.locator("pre").inner_text()) == 1000
    expect(text).to_contain_text("Download the recorded artifact")
    assert page.evaluate("window.injected") is None
    assert state.locator("*").count() < 250
    # The rest of the UI stays usable after opening a large snapshot.
    page.get_by_label("Selected simulation time in microseconds", exact=True).fill("0")
    state.locator(":scope > summary").click()
    expect(state.locator(":scope > .json-tree")).to_be_empty()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert errors == []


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
    # Await inspection requests too, so the mutation invalidates the download,
    # rather than racing an unfinished initial detail request.
    page.evaluate("() => window.quorum.openRun(window.quorum.state.runs.find(r => r.name === 'seed0-control').id)")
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


def test_synchronized_inspection_and_comparison(browser_app, request):
    page, manifest, errors = browser_app
    login(page)
    page.get_by_role("button", name="seed0-control", exact=True).click()
    expect(page.get_by_text("Synchronized evidence", exact=True)).to_be_visible()
    expect(page.locator(".event-list button").first).to_be_visible()
    page.locator(".event-list button").first.click()
    expect(page.get_by_text("Recorded event ·", exact=False)).to_be_visible()
    expect(page.locator("#inspection-mount")).to_contain_text("exact source commit")
    page.get_by_label("Recorded subject ID", exact=True).fill("A")
    page.get_by_label("Recorded perspective", exact=True).select_option("agent")
    page.get_by_label("Selected simulation time in microseconds", exact=True).fill("100000000")
    page.get_by_role("button", name="Inspect time", exact=True).click()
    expect(page.locator(".inspection-lane")).to_contain_text("Recorded agent input")
    expect(page.get_by_text("Recorded state / view", exact=True)).to_be_visible()
    page.get_by_label("Select seed0-control", exact=True).check()
    page.get_by_label("Select seed0-held", exact=True).check()
    page.locator("#compare").click()
    expect(page.get_by_role("heading", name="Compare recorded runs")).to_be_visible()
    expect(page.locator("#comparison .inspection-lane")).to_have_count(2)
    expect(page.locator("#comparison")).to_contain_text("balance_a")
    expect(page.locator("#comparison")).to_contain_text("First recorded observation difference")
    expect(page.locator("#comparison .event-list button").first).to_be_visible(timeout=20000)
    page.get_by_role("button", name="Swap baseline", exact=True).click()
    expect(page.locator("#comparison > p").first).to_contain_text("Baseline: seed0-held", timeout=20000)
    expect(page.locator("#comparison .event-list button").first).to_be_visible(timeout=20000)
    expect(page.locator("#comparison").get_by_text("Recorded state / view", exact=True)).to_have_count(2, timeout=30000)
    for lane in page.locator("#comparison .inspection-lane").all():
        expect(lane.locator(".event-list button").first).to_be_visible(timeout=20000)
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path=f"data/ui-evidence/phase4-{request.node.callspec.id}.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=f"data/ui-evidence/phase4-mobile-{request.node.callspec.id}.png", full_page=True)
    page.get_by_role("button", name="Close comparison", exact=True).click()
    expect(page.locator("#comparison")).to_be_hidden()
    assert errors == []


def test_browser_exact_chart_point_and_recorded_payload(browser_app, explorer_store, request):
    import json

    from quorum.storage.models import MetricDefinition, MetricResult
    from tests.storage_contract import artifact, commit, seed

    page, _, errors = browser_app
    login(page)
    store = explorer_store
    _, _, run = seed(store, name="Synthetic chart fixture", horizon=10)
    commit(store, run)
    payload = {"codec": "quorum.metric-series.v1", "points": [{"time_us": 1, "value": 7}, {"time_us": 2, "value": 9}]}
    output = artifact(store, run, "series.json", json.dumps(payload).encode())
    definition = MetricDefinition(namespace="test", name="value", version="1", code_hash="x", units="count")
    store.register_metric_definition(definition, key="chart-definition")
    store.finalize_run(run.id, "completed", expected_revision=store.get_run(run.id)["revision"], metrics=[
        MetricResult(run_id=run.id, definition_id=definition.id, metric_key="value", value_json=9,
                     source_commit_seq=1, series_artifact_id=output.id)], key="chart-final")
    page.get_by_role("button", name="Refresh", exact=True).click()
    page.get_by_role("button", name="Synthetic chart fixture", exact=True).click()
    page.get_by_label("Chart series", exact=True).select_option("value")
    expect(page.locator(".chart-box circle")).to_have_count(2)
    page.locator(".chart-box circle").first.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".chart-box")).to_contain_text("exact 1 μs: 7 count")
    expect(page.get_by_label("Selected simulation time in microseconds", exact=True)).to_have_value("1")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path=f"data/ui-evidence/phase4-chart-{request.node.callspec.id}.png", full_page=True)
    assert errors == []
