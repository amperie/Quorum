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
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False, timeout_graceful_shutdown=3))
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
    page.locator("#all-runs").click()
    expect(page.locator("#runs tr")).to_have_count(2)


def test_experiment_charts_overlay_runs(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.get_by_role("button", name="Experiments", exact=True).click() if page.get_by_role("button", name="Experiments", exact=True).count() else page.locator("#browse-experiments").click()
    page.evaluate("id => window.quorum.state.experiment = id", manifest["experiment_id"])
    page.evaluate("id => {location.hash=encodeURIComponent(JSON.stringify({experiment:id,screen:'experiment'}));}", manifest["experiment_id"])
    page.reload()
    metric = page.get_by_label("Experiment metric", exact=True)
    expect(metric).to_be_enabled(timeout=30000)
    expect(page.locator('.experiment-chart-plot svg').first).to_be_visible(timeout=30000)
    expect(page.locator(".run-legend strong")).to_have_text("Runs · 2 of 2 shown")
    assert page.locator('.experiment-chart-plot [data-run-id]').evaluate_all("nodes => new Set(nodes.map(n=>n.dataset.runId)).size") == 2
    assert not errors


def test_experiment_efficiency_chart_shows_full_recorded_timeline(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    config = load_config(Path("tests/market/fixtures/efficiency_two_agents.yaml"))
    manifest = EngineExperiments(explorer_store).execute(config, [7, 8], arms=[{"arm_id": "baseline"}])
    page.evaluate("id => {location.hash=encodeURIComponent(JSON.stringify({experiment:id,screen:'experiment'}));}", manifest["experiment_id"])
    page.reload()
    metric = page.get_by_label("Experiment metric", exact=True)
    expect(metric).to_be_enabled(timeout=30000)
    metric.select_option("allocative_efficiency_percent")
    chart = page.locator('.experiment-chart-plot svg')
    expect(chart).to_have_count(1, timeout=30000)
    expect(page.get_by_text("Final summary values shown", exact=False)).to_have_count(0)
    expect(chart.locator("polyline")).to_have_count(2)
    expect(page.get_by_label("Experiment chart axis")).to_have_value("steps")
    expect(chart).to_contain_text("Round 1")
    page.get_by_label("Experiment chart axis").select_option("time")
    expect(chart).to_contain_text("seconds")
    page.get_by_label("Experiment chart axis").select_option("steps")
    expect(chart).to_contain_text("Round 1")
    assert chart.locator("circle").count() > 4
    assert chart.locator("circle").evaluate_all("nodes => new Set(nodes.map(n=>n.getAttribute('cx'))).size") > 2
    assert not errors


def test_login_and_current_run_survive_reload_and_new_browser_context(browser_app):
    page, manifest, errors = browser_app
    login(page)
    run = manifest["runs"][0]["run_id"]
    page.evaluate("id => window.quorum.openRun(id)", run)
    expect(page.locator("#run-facts")).to_contain_text("Elapsed run time")
    expect(page.locator("#run-facts")).to_contain_text("Planned rounds")
    expect(page.locator("#run-facts")).not_to_contain_text("Not recorded")
    run_tab(page, "Technical evidence")
    page.reload()
    expect(page.locator("#workspace")).to_be_visible()
    expect(page.locator("#run-technical")).to_be_visible()
    assert page.evaluate("window.quorum.state.active") == run
    assert page.evaluate("window.quorum.state.token") == ""
    assert "quorum_session" not in page.evaluate("document.cookie")
    cookies = page.context.cookies()
    session = next(c for c in cookies if c["name"] == "quorum_session")
    assert session["httpOnly"] and session["expires"] > time.time() + 29 * 86400
    context = page.context.browser.new_context(storage_state=page.context.storage_state())
    try:
        reopened = context.new_page()
        reopened.goto(page.url)
        expect(reopened.locator("#run-technical")).to_be_visible()
        reopened.get_by_role("button", name="Disconnect", exact=True).click()
        expect(reopened.locator("#login")).to_be_visible()
        reopened.reload()
        expect(reopened.locator("#login")).to_be_visible()
    finally:
        context.close()
    page.evaluate("ids => window.compareRuns(ids)", [r["run_id"] for r in manifest["runs"]])
    page.reload()
    expect(page.locator("#comparison")).to_be_visible()
    expect(page.locator("#detail")).to_be_hidden()
    assert errors == []


def test_compact_market_event_surfaces_observations_and_keeps_raw_collapsed(browser_app):
    from quorum.runner import build_engine
    from quorum.services.presentation import event_summary
    page, _, errors = browser_app
    login(page)
    assert page.evaluate("window.quorum.seconds(30000000, 120000000)") == "0.5 min"
    assert page.evaluate("window.quorum.seconds(1800000000, 7200000000)") == "0.5 h"
    config = load_config(Path("configs/market/market_first_trade.yaml"))
    engine = build_engine(config)
    engine.run()
    event = next(e for e in engine.events if e.kind == "core.decided" and e.time_us == 3000000)
    row = {"type": event.kind, "sim_time_us": str(event.time_us), "payload_json": {
        "engine_event": engine.registry.codec.encode(event)}}
    row["presentation"] = event_summary(row, config.model_dump())
    row["presentation"]["fields"]["Untrusted label"] = '<img src=x onerror="window.injected=true">'
    page.evaluate("e => document.querySelector('main').prepend(window.quorum.eventSummary(e))", row)
    card = page.locator(".event-summary")
    expect(card).to_contain_text("Submit order")
    expect(card.get_by_role("heading", name="What buyer observed")).to_be_visible()
    expect(card).to_contain_text("best ask $100.00 USD")
    assert card.locator("details[open]").count() == 0
    assert card.locator("img").count() == 0
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    card.screenshot(path="data/ui-evidence/compact-market-event.png")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    card.get_by_text("Raw recorded event · technical details", exact=True).click()
    expect(card.locator("details[open]")).to_have_count(1)
    assert errors == []


def test_market_routine_events_can_be_restored(browser_app, explorer_store):
    from quorum.services.engine_runs import EngineRuns
    page, _, errors = browser_app
    login(page)
    run = EngineRuns(explorer_store).execute(load_config(Path("configs/market/market_first_trade.yaml")))
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    run_tab(page, "Timeline & decisions")
    mount = page.locator("#inspection-mount")
    expect(mount).to_contain_text("routine events hidden")
    expect(mount.locator(".event-list").get_by_role("button", name="Market feed updated", exact=False)).to_have_count(0)
    mount.locator(".inspection-lane").get_by_label("Show routine events", exact=True).check()
    expect(mount.locator(".event-list").get_by_role("button", name="Market feed updated", exact=False).first).to_be_visible()
    mount.locator(".event-list").get_by_role("button", name="Agent decision", exact=False).first.click()
    expect(mount.locator(".event-summary")).to_contain_text("No actions proposed")
    assert errors == []


def run_tab(page, title):
    page.locator('#run-tabs').get_by_role('button', name=title, exact=True).click()
    if title == 'Technical evidence':
        expect(page.locator('#run-provenance')).to_contain_text('Run ID, configuration and provenance')
    if title == "Timeline & decisions":
        summary = page.get_by_text("Advanced timeline inspection", exact=True)
        expect(summary).to_be_visible()
        if not summary.evaluate("e => e.parentElement.open"):
            summary.click()


def test_experiment_explanation_uses_actual_metrics_and_handles_stale_evidence(browser_app, explorer_store):
    from quorum.storage.models import Experiment
    from tests.test_story_api import stored_story
    page, manifest, errors = browser_app
    login(page)
    experiment, runs = stored_story(explorer_store)
    page.get_by_role("button", name="Refresh", exact=True).click()
    page.locator(f'#runs button[data-experiment-id="{experiment.id}"]').first.click()
    page.get_by_role("button", name="One repetition", exact=True).click()
    story = page.locator("#story")
    expect(story).to_be_visible()
    expect(story).to_contain_text("$0.06 higher")
    expect(story).to_contain_text("$0.04 lower")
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
    expect(story).to_have_attribute("inert", "")
    assert errors == []


def test_summary_failure_stays_visible_and_can_retry(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.route("**/experiment-summary", lambda route: route.fulfill(
        status=500, content_type="application/json", body='{"error":{"message":"Summary test failure"}}'))
    page.locator("#runs button[data-experiment-id]").first.click()
    page.get_by_role("button", name="One repetition", exact=True).click()
    story = page.locator("#story")
    expect(story).to_contain_text("Experiment summary could not load")
    expect(story).to_contain_text("Summary test failure")
    page.evaluate("window.quorum.notice()")
    expect(story).to_contain_text("Summary test failure")
    page.unroute("**/experiment-summary")
    story.get_by_role("button", name="Retry experiment summary", exact=True).click()
    expect(story).to_contain_text("Automatic comparison unavailable")
    assert errors == []


def test_run_details_explain_outcomes_and_defer_expensive_evidence(browser_app, explorer_store):
    from tests.test_story_api import stored_story
    page, _, errors = browser_app
    login(page)
    _, runs = stored_story(explorer_store)
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.evaluate("id => window.quorum.openRun(id)", runs[0].id)
    expect(page.locator(".detail-heading")).to_contain_text("No rumor")
    page.get_by_text("Run & recording details", exact=True).click()
    expect(page.locator("#run-facts")).to_contain_text("Elapsed run timeNot recorded")
    expect(page.locator("#run-overview")).to_contain_text("$0.02")
    expect(page.locator("#run-overview")).to_contain_text("34 samples")
    expect(page.get_by_role("heading", name="Run timeline", exact=True)).to_have_count(0)
    expect(page.locator(".state-changes summary")).to_have_text("Recorded state changes")
    # The workspace may poll cleanup status and fetch a bounded hierarchy and
    # optional summary. Those are distinct from heavy inspection/artifact reads.
    # The actual baseline workspace uses seven requests for this path.
    assert len(requests) <= 7
    assert not any(any(path in url for path in ("/inspection", "/views?", "/artifacts?")) for url in requests)
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path="data/ui-evidence/run-overview.png", full_page=True)
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    expect(page.get_by_role("heading", name="Run timeline", exact=True)).to_be_visible()
    assert len(requests) <= 9  # Bounded activity reads; advanced inspection stays closed.
    assert not any("/inspection" in url or "/views?" in url for url in requests)
    expect(page.locator("#inspection-mount")).to_contain_text("Select a card")
    run_tab(page, "Technical evidence")
    expect(page.locator("#artifacts")).to_contain_text("experiment_metrics.json")
    before = len(requests)
    run_tab(page, "Overview")
    run_tab(page, "Technical evidence")
    assert len(requests) == before
    run_tab(page, "Overview")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path="data/ui-evidence/run-overview-mobile.png", full_page=True)
    assert errors == []


def test_scope_navigation_closes_previous_run(browser_app):
    page, _, errors = browser_app
    login(page)
    page.evaluate("() => window.quorum.openRun(window.quorum.state.runs[0].id)")
    expect(page.locator("#detail")).to_be_visible()
    assert page.locator("#detail").evaluate("e => e.getBoundingClientRect().top < window.innerHeight")
    page.locator('#breadcrumbs button').nth(1).click()
    expect(page.locator("#detail")).to_be_hidden()
    page.get_by_role("button", name="One repetition", exact=True).click()
    expect(page.locator("#story")).to_contain_text("Automatic comparison unavailable")
    assert errors == []


def test_identical_reads_share_work_and_run_filters_keep_pinned_summary(browser_app):
    page, _, errors = browser_app
    login(page)
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.evaluate("() => Promise.all([window.quorum.api('/context'), window.quorum.api('/context')])")
    assert sum(url.endswith("/context") for url in requests) == 1
    page.locator("#runs button[data-experiment-id]").first.click()
    page.get_by_role("button", name="One repetition", exact=True).click()
    expect(page.locator("#story")).to_contain_text("Automatic comparison unavailable")
    before = sum("/experiment-summary" in url for url in requests)
    page.get_by_role('button', name='Runs', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(2)
    assert sum("/experiment-summary" in url for url in requests) == before
    expect(page.locator("#story")).to_have_count(0)
    assert errors == []


def test_file_pages_are_bounded_and_use_consistent_cursors(browser_app, explorer_store):
    from quorum.storage.models import ArtifactSpec, Owner
    page, manifest, errors = browser_app
    run_id = manifest["runs"][0]["run_id"]
    for index in range(25):
        spec = ArtifactSpec(owner=Owner(kind="run", id=run_id), logical_name=f"extra-{index}.json")
        explorer_store.put_artifact(spec, b"{}", key=spec.id)
    login(page)
    page.evaluate("id => window.quorum.openRun(id)", run_id)
    run_tab(page, "Technical evidence")
    expect(page.locator("#artifacts .artifact-row")).to_have_count(20)
    first = page.locator("#artifacts").inner_text()
    page.get_by_role("button", name="Next file page", exact=True).click()
    expect(page.get_by_role("button", name="First file page", exact=True)).to_be_enabled()
    assert page.locator("#artifacts .artifact-row").count() <= 20
    assert page.locator("#artifacts").inner_text() != first
    page.get_by_role("button", name="First file page", exact=True).click()
    expect(page.get_by_role("button", name="First file page", exact=True)).to_be_disabled()
    assert page.locator("#artifacts").inner_text() == first
    assert errors == []


def test_non_e1_experiment_has_no_fabricated_summary(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.locator("#runs button[data-experiment-id]").first.click()
    page.get_by_role("button", name="One repetition", exact=True).click()
    expect(page.locator("#story")).to_contain_text("Automatic comparison unavailable")
    expect(page.locator("#story")).not_to_contain_text("cents higher")
    page.get_by_role("button", name="All runs", exact=True).click()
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
    page.locator(f'#runs button[data-experiment-id="{experiment.id}"]').first.click()
    page.get_by_role("button", name="One repetition", exact=True).click()
    story = page.locator("#story")
    story.get_by_role("button", name="What happened", exact=True).click()
    expect(story.get_by_role("group", name="Recorded experiment event lanes")).to_be_visible()
    expect(story.locator('path[aria-label="Recorded branch at 1 µs through parent commit 1"]')).to_have_count(1)
    inherited = story.get_by_role("button", name="1 µs · tick · #1 · inherited", exact=True)
    panel = story.locator("details").filter(has=page.get_by_text("Timeline child ·", exact=False)).first
    panel.locator(":scope > summary").click()
    expect(inherited).to_be_visible()
    page.screenshot(path="data/ui-evidence/actual-experiment-timeline.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path="data/ui-evidence/actual-experiment-timeline-mobile.png", full_page=True)
    inherited.click()
    expect(story).to_contain_text("inherited from parent")
    expect(panel).not_to_contain_text("tick · #2")
    story.get_by_role("button", name="Inspect state / agent view at this event", exact=True).click()
    expect(page.locator(".activity-panel")).to_contain_text("Technical record")
    page.go_back()
    expect(story.get_by_role("group", name="Recorded experiment event lanes")).to_be_visible()
    page.get_by_label("Timeline start (seconds)").fill("2")
    page.get_by_label("Timeline end (seconds)").fill("1")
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
    run_tab(page, "Timeline & decisions")
    page.get_by_role("button", name="Inspect time", exact=True).click()
    state = page.get_by_text("Recorded state / view at selected commit", exact=True).locator("..")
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
    page.get_by_label("Selected simulation time in seconds", exact=True).fill("0")
    state.locator(":scope > summary").click()
    expect(state.locator(":scope > .json-tree")).to_be_empty()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert errors == []


def test_real_engine_browser_discovery_details_and_download(browser_app, request):
    page, manifest, errors = browser_app
    login(page)
    page.locator(f'#runs button[data-run-name*="{manifest["runs"][0]["run_id"][:8]}"]').click()
    expect(page.locator("#detail")).to_be_visible()
    run_tab(page, "Technical evidence")
    expect(page.locator("#metrics")).to_contain_text("balance_a")
    expect(page.locator("#lineage")).to_contain_text("Root run")
    with page.expect_download() as download:
        page.locator("#artifacts .artifact-row").filter(has_text="result.json").get_by_role("button", name="Download").click()
    assert download.value.suggested_filename == "result.json"
    page.get_by_role('button', name='Back to runs', exact=True).click()
    page.get_by_label("Run name", exact=True).fill("held")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.locator("#runs tr")).to_have_count(1)
    expect(page.locator("#runs")).to_contain_text("Messages held")
    page.get_by_label("Run name", exact=True).fill("does-not-exist")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.locator("#empty")).to_be_visible()
    page.get_by_label("Run name", exact=True).fill("")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.locator("#runs tr")).to_have_count(2)
    page.evaluate("""ids => { const buttons = [...document.querySelectorAll('#runs button[data-run-name]')]; for(const id of ids)buttons.find(b => b.dataset.runName.includes(id.slice(0,8))).click(); }""",
                  [run["run_id"] for run in manifest["runs"]])
    expect(page.locator("#run-identity")).to_have_text(manifest["runs"][1]["run_id"])
    page.get_by_role('button', name='Back to runs', exact=True).click()
    page.locator(f'#runs button[data-run-name*="{manifest["runs"][0]["run_id"][:8]}"]').click()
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
    run_tab(page, "Technical evidence")
    expect(page.locator("#detail")).to_be_visible()
    explorer_store.create_experiment(Experiment(name="Concurrent experiment", scenario="toy"), key="concurrent")
    page.locator("#artifacts button").first.click()
    expect(page.locator("#notice")).to_contain_text("refresh")
    expect(page.locator("#detail")).to_have_attribute("inert", "")
    page.get_by_role("button", name="Refresh", exact=True).click()
    page.get_by_role("button", name="Back to runs", exact=True).click()
    expect(page.locator("#runs tr")).to_have_count(2)
    original = explorer_store.get_run(manifest["runs"][0]["run_id"])
    hostile = '<img src=x onerror="window.injected=true">'
    explorer_store.create_run(Run(experiment_id=original["experiment_id"], episode_id=original["episode_id"], arm="default", name=hostile), key="hostile-name")
    page.get_by_role("button", name="Refresh", exact=True).click()
    expect(page.locator("#runs tr")).to_have_count(3)
    expect(page.locator("#runs button[data-run-name]").filter(has_text=hostile)).to_have_count(1)
    assert page.evaluate("window.injected === undefined")
    assert page.locator("#runs img").count() == 0
    page.get_by_role("button", name="Disconnect", exact=True).click()
    expect(page.locator("#login")).to_be_visible()
    assert errors == []


def test_synchronized_inspection_and_comparison(browser_app, request):
    page, manifest, errors = browser_app
    login(page)
    page.locator(f'#runs button[data-run-name*="{manifest["runs"][0]["run_id"][:8]}"]').click()
    expect(page.locator("#run-tabs")).to_be_visible()
    run_tab(page, "Timeline & decisions")
    expect(page.get_by_text("Follow the recorded sequence", exact=True)).to_be_visible()
    expect(page.locator(".event-list button").first).to_be_visible()
    page.locator(".event-list button").first.click()
    expect(page.get_by_role("heading", name="Recorded event ·", exact=False)).to_be_visible()
    expect(page.locator("#inspection-mount")).to_contain_text("exact source commit")
    page.get_by_label("Recorded subject ID", exact=True).fill("A")
    page.get_by_label("Recorded perspective", exact=True).select_option("agent")
    page.get_by_label("Selected simulation time in seconds", exact=True).fill("100")
    page.get_by_role("button", name="Inspect time", exact=True).click()
    expect(page.locator(".inspection-lane")).to_contain_text("Recorded agent input")
    expect(page.get_by_text("Recorded state / view at selected commit", exact=True)).to_be_visible()
    page.get_by_role('button', name='Back to runs', exact=True).click()
    for run in manifest["runs"]:
        page.locator(f'#runs input[data-run-id="{run["run_id"]}"]').check()
    page.locator("#compare").click()
    expect(page.get_by_role("heading", name="Compare recorded runs")).to_be_visible()
    expect(page.locator("#comparison .inspection-lane")).to_have_count(2)
    page.locator("#comparison").get_by_text("Technical comparison evidence", exact=True).click()
    exact = page.locator("#comparison").get_by_text("All recorded metric identities and exact values", exact=True)
    exact.click()
    # Each technical metric object and scalar identity is lazy by design.
    collection = exact.locator("..")
    entries = collection.locator(":scope > .json-tree > details")
    expect(entries).to_have_count(7)
    for entry in entries.all():
        entry.locator(":scope > summary").click()
        key = entry.get_by_text("metric_key · string", exact=True)
        if key.count():
            key.click()
    expect(collection).to_contain_text("balance_a")
    expect(page.get_by_role("row", name="Account A balance 3 toy units 3 toy units 0 toy units")).to_be_visible()
    expect(page.locator("#comparison")).to_contain_text("First recorded observation difference")
    expect(page.locator("#comparison .event-list button").first).to_be_visible(timeout=20000)
    page.get_by_role("button", name="Swap baseline", exact=True).click()
    expect(page.locator("#comparison > p").first).to_contain_text("Baseline: held · seed 0", timeout=20000)
    expect(page.locator("#comparison .event-list button").first).to_be_visible(timeout=20000)
    expect(page.locator("#comparison").get_by_text("Recorded state / view at selected commit", exact=True)).to_have_count(0)
    page.locator("#comparison").get_by_role("button", name="Inspect time", exact=True).click()
    expect(page.locator("#comparison").get_by_text("Recorded state / view at selected commit", exact=True)).to_have_count(2, timeout=30000)
    for lane in page.locator("#comparison .inspection-lane").all():
        expect(lane.locator(".event-list button").first).to_be_visible(timeout=20000)
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path=f"data/ui-evidence/phase4-{request.node.callspec.id}.png", full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=f"data/ui-evidence/phase4-mobile-{request.node.callspec.id}.png", full_page=True)
    for width in (1440, 1024, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 900})
        page.locator("#comparison").evaluate("e => e.scrollIntoView({block:'start'})")
        page.screenshot(path=f"data/ui-evidence/audit-comparison-{width}.png")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
        assert page.locator("#comparison .inspection-controls label").evaluate_all(
            "nodes => nodes.every(e => e.scrollWidth <= e.clientWidth + 1)"), width
    page.get_by_role("button", name="Close comparison", exact=True).click()
    expect(page.locator("#comparison")).to_be_hidden()
    assert errors == []


@pytest.mark.parametrize("values", [(7, 9), (10**18, 2 * 10**18), (-1, -1)])
def test_browser_exact_chart_point_and_recorded_payload(browser_app, explorer_store, request, values):
    import json

    from quorum.storage.models import MetricDefinition, MetricResult
    from tests.storage_contract import artifact, commit, seed

    page, _, errors = browser_app
    login(page)
    store = explorer_store
    _, _, run = seed(store, name="Synthetic chart fixture", horizon=10)
    commit(store, run)
    payload = {"codec": "quorum.metric-series.v1", "points": [{"time_us": 1, "value": values[0]}, {"time_us": 2, "value": values[1]}]}
    output = artifact(store, run, "series.json", json.dumps(payload).encode())
    definition = MetricDefinition(namespace="test", name="value", version="1", code_hash="x", units="count")
    store.register_metric_definition(definition, key="chart-definition")
    store.finalize_run(run.id, "completed", expected_revision=store.get_run(run.id)["revision"], metrics=[
        MetricResult(run_id=run.id, definition_id=definition.id, metric_key="value", value_json=values[1],
                     source_commit_seq=1, series_artifact_id=output.id)], key="chart-final")
    page.get_by_role("button", name="Refresh", exact=True).click()
    page.locator(f'#runs button[data-run-name*="{run.id[:8]}"]').click()
    expect(page.locator("#run-tabs")).to_be_visible()
    run_tab(page, "Charts")
    page.get_by_role("button", name="Show recorded charts", exact=True).click()
    page.get_by_label("Chart series", exact=True).select_option("value")
    expect(page.locator(".chart-box circle")).to_have_count(2)
    page.locator(".chart-box circle").first.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".chart-box")).to_contain_text(f"recorded 1 µs: {values[0]} count")
    expect(page.locator(".chart-box svg")).to_contain_text("count")
    expect(page.locator(".chart-box svg")).to_contain_text("1 µs")
    assert page.locator(".chart-box svg text").evaluate_all(
        "nodes => nodes.every(e => {const b=e.getBBox();return b.x>=0 && b.x+b.width<=800;})")
    assert page.locator(".chart-box .time-marker").get_attribute("x1") == page.locator(".chart-box circle").first.get_attribute("cx")
    expect(page.get_by_label("Overview from · seconds", exact=True)).to_have_value("0.000001")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path=f"data/ui-evidence/phase4-chart-{request.node.callspec.id}.png", full_page=True)
    page.locator(".chart-box").screenshot(path="data/ui-evidence/audit-chart.png")
    page.set_viewport_size({"width": 320, "height": 900})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.locator(".chart-plot").evaluate("e => e.scrollWidth > e.clientWidth")
    assert errors == []


def test_exact_seconds_and_refresh_preserve_scope(browser_app):
    page, _, errors = browser_app
    login(page)
    assert page.evaluate("() => String(window.quorum.timeMicros(window.quorum.timeValue('9007199254740993')))") == "9007199254740993"
    assert page.evaluate("() => window.quorum.timeValue(1)") == "0.000001"
    assert page.evaluate("() => {try {window.quorum.timeMicros('0.0000001'); return false;} catch {return true;}}")
    page.locator("#runs button[data-experiment-id]").first.click()
    page.get_by_role("button", name="One repetition", exact=True).click()
    expect(page.locator("#story")).to_contain_text("Automatic comparison unavailable")
    page.get_by_role("button", name="Refresh", exact=True).click()
    assert page.evaluate("window.quorum.state.experiment")
    page.get_by_role("button", name="One repetition", exact=True).click()
    expect(page.locator("#story")).to_contain_text("Automatic comparison unavailable")
    assert errors == []


@pytest.mark.parametrize("bulk", [False, True])
def test_single_and_bulk_deletion_with_cancel(browser_app, explorer_store, bulk):
    from quorum.storage.queries import DiscoveryQuery
    page, _, errors = browser_app
    login(page)
    dialog = page.locator('#delete-dialog')
    page.locator('#runs tr').first.get_by_role('button', name='Delete').click()
    expect(page.locator('#delete-confirm')).to_be_enabled()
    page.get_by_role('button', name='Cancel', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(page.locator('#runs tr')).to_have_count(2)
    if bulk:
        page.get_by_label('Select all loaded runs', exact=True).check()
        expect(page.locator('#selection-count')).to_have_text('2')
        page.get_by_role('button', name='Delete selected', exact=True).click()
    else:
        page.locator('#runs tr').first.get_by_role('button', name='Delete').click()
    expect(page.locator('#delete-run-list li')).to_have_count(2 if bulk else 1)
    expect(page.locator('#delete-confirm')).to_be_enabled()
    if bulk:
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
        page.screenshot(path="data/ui-evidence/run-deletion-mobile.png", full_page=True)
    page.get_by_role('button', name='Delete permanently', exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(page.locator('#runs tr')).to_have_count(0 if bulk else 1)
    page.wait_for_function("async () => (await window.quorum.api('/deletions')).data.every(job => job.state === 'succeeded')")
    expect(page.locator('#deletion-progress')).to_have_count(0)
    expect(page.get_by_role('button', name='Delete selected', exact=True)).to_be_disabled()
    page.locator('header').get_by_role('button', name='All runs', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(0 if bulk else 1)
    expect(page.locator('.sidebar')).to_have_count(0)
    assert len(explorer_store.discover(DiscoveryQuery(kind='runs')).items) == (0 if bulk else 1)
    assert errors == []


def test_top_all_runs_clears_scope_and_refreshes_deleted_runs(browser_app):
    page, _, errors = browser_app
    login(page)
    expect(page.locator('#runs tr')).to_have_count(2)
    page.locator('#runs button[data-experiment-id]').first.click()
    expect(page.locator('#story')).to_be_visible()
    page.get_by_role('button', name='Runs', exact=True).click()
    page.locator('#search').fill('no matching run')
    page.get_by_role('button', name='Apply filters', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(0)
    top = page.locator('header').get_by_role('button', name='All runs', exact=True)
    top.click()
    expect(page.locator('#runs tr')).to_have_count(2)
    expect(page.locator('#search')).to_have_value('')
    expect(page.locator('#story')).not_to_be_visible()
    assert page.evaluate('window.quorum.state.experiment') == ''
    # Simulate a deletion in another client while this table remains open.
    page.evaluate('''async () => {
      const q=window.quorum,run_ids=[q.state.runs[0].id];
      const preview=(await q.post('/runs/delete',{run_ids})).data;
      await q.post('/runs/delete',{run_ids,fingerprint:preview.fingerprint});
    }''')
    expect(page.locator('#runs tr')).to_have_count(2)
    top.click()
    expect(page.locator('#runs tr')).to_have_count(1)
    expect(page.locator('.sidebar, #experiments')).to_have_count(0)
    page.set_viewport_size({'width': 320, 'height': 900})
    expect(top).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert errors == []


def test_experiment_arm_run_navigation_and_descriptions(browser_app, explorer_store):
    from quorum.core.experiments import ArmSpec

    page, _, errors = browser_app
    login(page)
    config = load_config(Path('configs/toy.yaml')).model_copy(update={
        'display_name': 'Transfer run', 'description': 'Measure transfers for this seed.'})
    result = EngineExperiments(explorer_store).execute(config, [42], name='Transfer policy study',
        description='Compare two transfer conditions.', arms=[
            ArmSpec(arm_id='baseline', label='Reference policy', description='Use the reference policy.'),
            ArmSpec(arm_id='treatment', label='Alternative policy', description='Test the alternative policy.')])
    page.locator('header').get_by_role('button', name='Experiments', exact=True).click()
    expect(page.locator('#navigation')).to_contain_text('Compare two transfer conditions.')
    page.locator('#navigation').get_by_role('button', name='Transfer policy study', exact=True).click()
    expect(page.locator('#scope-label')).to_have_text('Compare two transfer conditions.')
    page.get_by_role('button', name='Conditions', exact=True).click()
    expect(page.locator('.arm-cards')).to_contain_text('Use the reference policy.')
    expect(page.locator('.arm-cards')).to_contain_text('Test the alternative policy.')
    expect(page.locator('.hierarchy-matrix')).to_contain_text('seed 42')
    expect(page.locator('.hierarchy-matrix')).to_contain_text('Measure transfers for this seed.')
    expect(page.get_by_role('button', name='Compare matching runs', exact=True)).to_be_enabled()
    Path('data/ui-evidence').mkdir(parents=True, exist_ok=True)
    page.screenshot(path='data/ui-evidence/experiment-hierarchy.png', full_page=True)
    page.get_by_role('button', name='Conditions', exact=True).click()
    page.locator('.arm-cards').get_by_role('button', name='Browse Alternative policy runs', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(1)
    expect(page.locator('#breadcrumbs')).to_contain_text('Alternative policy')
    expect(page.locator('#filter-arm')).to_have_value('treatment')
    page.get_by_text('Additional exact filters', exact=True).click()
    page.locator('#filter-arm').fill('')
    page.get_by_role('button', name='Apply filters', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(2)
    expect(page.locator('#breadcrumbs')).not_to_contain_text('Alternative policy')
    page.get_by_role('button', name='Conditions', exact=True).click()
    page.locator('.arm-cards').get_by_role('button', name='Browse Alternative policy runs', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(1)
    page.locator('#runs button[data-run-name]').click()
    expect(page.locator('#run-hierarchy')).to_contain_text('Test the alternative policy.')
    expect(page.locator('#run-description')).to_have_text('Measure transfers for this seed.')
    expect(page.locator('#breadcrumbs')).to_contain_text('seed 42')
    baseline = next(r['run_id'] for r in result['runs'] if r['arm'] == 'baseline')
    page.get_by_label('Switch run', exact=True).select_option(baseline)
    expect(page.locator('#run-hierarchy')).to_contain_text('Use the reference policy.')
    page.reload()
    expect(page.locator('#run-hierarchy')).to_contain_text('Use the reference policy.')
    page.locator('#breadcrumbs').get_by_role('button', name='Transfer policy study', exact=True).click()
    expect(page.locator('#detail')).not_to_be_visible()
    page.get_by_role('button', name='Conditions', exact=True).click()
    page.get_by_role('button', name='Compare matching runs', exact=True).click()
    expect(page.locator('#comparison')).to_be_visible()
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.get_by_role('button', name='Close comparison', exact=True).click()
    page.get_by_label('Select all loaded runs', exact=True).check()
    page.get_by_role('button', name='Delete selected', exact=True).click()
    expect(page.locator('#delete-confirm')).to_be_enabled()
    page.get_by_role('button', name='Delete permanently', exact=True).click()
    expect(page.locator('#empty')).to_be_visible()
    expect(page.locator('.hierarchy-matrix')).to_have_count(0)
    expect(page.locator('#runs tr')).to_have_count(0)
    page.reload()
    expect(page.locator('#empty')).to_be_visible()
    expect(page.locator('#runs tr')).to_have_count(0)
    assert errors == []


def test_hierarchy_missing_and_duplicate_runs_are_not_paired(browser_app, explorer_store):
    from quorum.storage.models import Episode, Experiment, Run

    page, _, errors = browser_app
    login(page)
    experiment = Experiment(name='Incomplete study', scenario='toy_transfer', config_json={
        'description': '<img src=x onerror=alert(1)>',
        'arms': [{'arm_id': 'a', 'label': 'First arm', 'description': 'First condition.'},
                 {'arm_id': 'b', 'label': 'Second arm', 'description': 'Second condition.'}]})
    explorer_store.create_experiment(experiment, key=experiment.id)
    episode = Episode(experiment_id=experiment.id, episode_key='repeat-one', seed='7')
    explorer_store.create_episode(episode, key=episode.id)
    for i in range(2):
        run = Run(experiment_id=experiment.id, episode_id=episode.id, arm='a', name=f'Attempt {i}',
                  continuation_seed='7', config_json={'scenario': 'toy_transfer'})
        explorer_store.create_run(run, key=run.id)
    page.evaluate('id => window.openExperiment(id)', experiment.id)
    page.get_by_role('button', name='Conditions', exact=True).click()
    expect(page.locator('.hierarchy-matrix')).to_contain_text('Attempt 0')
    expect(page.locator('.hierarchy-matrix')).to_contain_text('Attempt 1')
    expect(page.locator('.hierarchy-matrix')).to_contain_text('No recorded run')
    expect(page.get_by_role('button', name='Compare matching runs', exact=True)).to_be_disabled()
    expect(page.locator('#scope-label')).to_have_text('<img src=x onerror=alert(1)>')
    expect(page.locator('#scope-label img')).to_have_count(0)
    page.set_viewport_size({'width': 320, 'height': 900})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('header').get_by_role('button', name='All runs', exact=True).click()
    expect(page.locator('#navigation')).not_to_be_visible()
    expect(page.locator('#story')).not_to_be_visible()
    assert errors == []
