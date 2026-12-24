"""Second independent external-pack acceptance exercise, from the public authoring recipe."""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "tests/fixtures/cleanroom_repeat"
QUESTION = "How many queued jobs finished by the simulation end?"


def cli(env: dict[str, str], *args: str, success: bool = True) -> dict:
    result = subprocess.run([sys.executable, "-m", "quorum", *args], cwd=ROOT,
                            env=env, capture_output=True, text=True, timeout=60)
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    return json.loads(result.stdout) if success else {}


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, str]]:
    work = tmp_path_factory.mktemp("queue-repeat")
    site = work / "site"
    subprocess.run(["uv", "pip", "install", "--offline", "--no-deps",
                    "--python", sys.executable, "--target", str(site),
                    str(PACK), str(ROOT / "examples/counter-pack")],
                   cwd=ROOT, check=True, timeout=90)
    env = dict(os.environ, PYTHONPATH=str(site))
    return work, env


def test_directory_oracle(installed: tuple[Path, dict[str, str]]) -> None:
    work, env = installed
    config = str(PACK / "minimal.yaml")
    recording = work / "recording"
    assert cli(env, "validate", "--config", config, "--output", str(recording))["valid"]
    result = cli(env, "run", "--config", config, "--output", str(recording))
    replay = cli(env, "replay", "--run", str(recording))
    assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
    assert json.loads((recording / "metrics.json").read_text())["fields"] == {
        "completed_jobs": 5, "waiting_jobs": 0, "executed_batches": 2,
    }
    events = [json.loads(line)["fields"] for line in
              (recording / "events.jsonl").read_text().splitlines()]
    observed = []
    processed = []
    samples = []
    for event in events:
        payload = event["payload"]["fields"]
        if event["kind"] == "core.decided":
            view = payload["views"]["tuple"][0]["fields"]
            assert view["actor_id"] == "worker" and view["public_data"] == {"tuple": []}
            observed.append((view["as_of_time_us"], view["private_data"]["tuple"][0]["fields"]))
        elif event["kind"] == "queue_repeat.processed":
            processed.append((event["time_us"], payload))
        elif event["kind"] == "core.round_metrics":
            sample = payload["samples"]["tuple"][0]["fields"]
            samples.append((event["time_us"], sample["value"], sample["participant"]))
    assert observed == [(0, {"capacity": 3, "waiting": 5}), (10, {"capacity": 3, "waiting": 2})]
    assert processed == [(1, {"jobs": 3, "waiting": 2}), (11, {"jobs": 2, "waiting": 0})]
    assert samples == [(0, 5, "worker"), (10, 2, "worker")]
    invalid = work / "bad-capacity.yaml"
    invalid.write_text(Path(config).read_text().replace("capacity: 3", "capacity: 0"))
    cli(env, "validate", "--config", str(invalid), "--output", str(work / "bad-output"),
        success=False)
    assert not (work / "bad-output").exists()
    # A modified recording must not verify silently.
    metrics = recording / "metrics.json"
    metrics.write_text(metrics.read_text().replace('"completed_jobs":5', '"completed_jobs":6'))
    cli(env, "replay", "--run", str(recording), success=False)


@contextmanager
def server(config: Path, env: dict[str, str], base: str) -> Iterator[None]:
    with (config.parent / "server.log").open("ab") as log:
        process = subprocess.Popen([sys.executable, "-m", "quorum", "ui", "serve",
                                    "--config", str(config)], cwd=ROOT, env=env,
                                   stdout=log, stderr=log)
        try:
            for _ in range(200):
                assert process.poll() is None
                try:
                    urllib.request.urlopen(base, timeout=.5).close()
                    break
                except OSError:
                    time.sleep(.1)
            else:
                pytest.fail("Explorer server did not become ready")
            yield
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)


def connect(page: Page, base: str, token: str) -> None:
    page.goto(base)
    page.get_by_label("Explorer access token").fill(token)
    page.get_by_role("button", name="Connect to workspace").click()
    expect(page.get_by_role("heading", name="Experiments", exact=True)).to_be_visible()


def select_experiment(page: Page, name: str) -> None:
    page.get_by_role("button", name=name, exact=True).click()
    page.get_by_role("button", name="Runs", exact=True).click()


def result_region(page: Page, label: str, result: str) -> None:
    expect(page.get_by_role("region", name=label, exact=True).get_by_text(result, exact=True)
           ).to_be_visible(timeout=20000)


def test_actual_browser_repeat(installed: tuple[Path, dict[str, str]]) -> None:
    work, env = installed
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}/"
    config = work / "deployment.yaml"
    config.write_text(f"web:\n  host: 127.0.0.1\n  port: {port}\n  log_file: ui.log\n"
                      "storage:\n  backend: file\n  secrets_file: .env\n"
                      "  file:\n    root: disposable-store\n")
    token = secrets.token_hex(32)
    secret = work / ".env"
    secret.write_text(f"QUORUM_EXPLORER_TOKEN={token}\n")
    secret.chmod(0o600)
    storage = ("--storage-config", str(config))
    runs = cli(env, "store", "experiment", "--config", str(PACK / "minimal.yaml"),
               "--seeds", "31:33", *storage)["runs"]
    assert {(r["arm"], r["seed"], r["status"]) for r in runs} == {
        (a, s, "completed") for a in ("single", "triple") for s in (31, 32)}
    for run in runs:
        verified = cli(env, "store", "replay", "--run", run["run_id"], *storage)
        assert verified["replay_verified"] and verified["final_hash"] == run["result_hash"]
    yaml = (PACK / "minimal.yaml").read_text()
    for mode, content in (
        ("invalid", yaml.replace("capacity: 3", "capacity: 3\n  invalid_presentation: true")),
        ("empty", yaml.replace("initial_jobs: 5", "initial_jobs: 0")),
    ):
        profile = work / f"{mode}.yaml"
        profile.write_text(content.replace("run_id: queue-repeat", f"run_id: queue-{mode}"))
        assert cli(env, "store", "run", "--config", str(profile), *storage)["status"] == "completed"
    assert cli(env, "store", "run", "--config",
               str(ROOT / "examples/counter-pack/counter.yaml"), *storage)["status"] == "completed"

    axe_source = (ROOT / "frontend/node_modules/axe-core/axe.min.js").read_text()
    chromium = os.getenv("QUORUM_CHROMIUM_EXECUTABLE")
    if not chromium and Path("/tmp/chromium").is_file():
        chromium = "/tmp/chromium"
    with sync_playwright() as pw, server(config, env, base):
        browser = pw.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(20000)
        requests: list[str] = []
        page.on("request", lambda req: requests.append(req.url))
        connect(page, base, token)
        expect(page.get_by_role("button", name="counter-example", exact=True)).to_be_visible()
        select_experiment(page, "experiment-queue-repeat")
        expect(page.get_by_text("4 runs loaded")).to_be_visible()
        page.get_by_role("button", name=re.compile(r"^triple · seed 31")).click()
        expect(page.get_by_role("heading", name=QUESTION, exact=True)).to_be_visible()
        result_region(page, "Completed jobs", "5 jobs")
        result_region(page, "Waiting jobs", "0 jobs")
        result_region(page, "Executed batches", "2 batches")
        expect(page.get_by_text("Deterministic fixture; this is not statistical evidence.")).to_be_visible()
        before_evidence = list(requests)
        assert not any("/metrics?" in url and "filters=" in url for url in before_evidence)
        page.screenshot(path=work / "overview-desktop.png", full_page=True)
        completed = page.get_by_role("region", name="Completed jobs", exact=True)
        disclosure = completed.get_by_text("Definition & evidence", exact=True)
        disclosure.focus()
        page.keyboard.press("Enter")
        expect(completed.get_by_text("Jobs completed before the horizon.")).to_be_visible()
        completed.get_by_role("button", name="Inspect recorded metric").click()
        # Acceptance checks the real fetched metric payload as well as presentation.
        expect(completed.get_by_text("Full recorded run · measurement version 1")).to_be_visible()
        page.screenshot(path=work / "metric-evidence.png", full_page=True)
        expect(completed.get_by_role("heading", name="Exact recorded measurement")).to_be_visible()
        expect(completed.get_by_text("completed_jobs", exact=True)).to_be_visible()
        assert re.search(r'term: Recorded value\n\s+- definition: "5"', completed.aria_snapshot())
        assert re.search(r'term: Source commit\n\s+- definition: "5"', completed.aria_snapshot())
        exact_requests = requests[len(before_evidence):]
        print("Metric disclosure requests:", exact_requests)
        assert any("/metrics?" in url and "filters=" in url for url in exact_requests)
        assert any("/metric-definitions?" in url for url in exact_requests)


        page.get_by_role("button", name="Timeline & decisions").click()
        page.get_by_role("button", name="Round 2 Agent decision", exact=True).click()
        page.get_by_role("button", name="Recorded observations for worker").click()
        detail = page.get_by_role("complementary", name="Interaction detail")
        expect(detail.get_by_role("heading", name="Recorded event · Worker's recorded observation")).to_be_visible()
        expect(detail.get_by_text("10 µs", exact=True).last).to_be_visible()
        expect(detail.get_by_text("Worker's recorded observation", exact=False).last).to_be_visible()
        snapshot = detail.aria_snapshot()
        assert re.search(r"term: Waiting at decision\n\s+- definition: 2 jobs", snapshot)
        assert re.search(r"term: Batch capacity\n\s+- definition: 3 jobs", snapshot)
        assert re.search(r'term: Public inputs in this view\n\s+- definition: "0"', snapshot)
        assert re.search(r'term: Private inputs in this view\n\s+- definition: "1"', snapshot)

        page.screenshot(path=work / "observation.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.evaluate(axe_source)
        selected_violations = page.evaluate("async () => (await axe.run()).violations")
        assert not selected_violations, [(v["id"], v["impact"], [n["target"] for n in v["nodes"]]) for v in selected_violations]
        page.set_viewport_size({"width": 1440, "height": 900})

        page.get_by_role("button", name="Back to runs").click()
        page.get_by_role("checkbox", name=re.compile(r"^Select triple · seed 31")).check()
        page.get_by_role("checkbox", name=re.compile(r"^Select single · seed 31")).check()
        page.get_by_role("button", name="Compare selected 2").click()
        expect(page.get_by_role("heading", name="Recorded final outcomes")).to_be_visible()
        row = page.get_by_role("row", name=re.compile(r"^Completed jobs"))
        expect(row).to_contain_text("5 jobs")
        expect(row).to_contain_text("2 jobs")
        expect(row).to_contain_text("-3 jobs")
        page.get_by_role("button", name="Swap baseline").click()
        expect(row).to_contain_text("3 jobs")
        expect(row).not_to_contain_text("-3 jobs")
        page.screenshot(path=work / "comparison.png", full_page=True)

        page.get_by_role("button", name="Close comparison").click()
        page.get_by_role("button", name=re.compile(r"^triple · seed 31")).click()
        result_region(page, "Completed jobs", "5 jobs")
        page.get_by_role("combobox", name="Switch run").select_option(label=
            "One-job capacity · seed 31 · seed31-single · completed")
        result_region(page, "Completed jobs", "2 jobs")
        page.reload()
        result_region(page, "Completed jobs", "2 jobs")
        for width in (390, 320):
            page.set_viewport_size({"width": width, "height": 844})
            result_region(page, "Completed jobs", "2 jobs")
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.evaluate(axe_source)
            a11y = page.evaluate("async () => (await axe.run()).violations")
            (work / f"axe-{width}.json").write_text(json.dumps(a11y, indent=2))
            assert not a11y, [(v["id"], v["impact"]) for v in a11y]
            page.screenshot(path=work / f"overview-{width}.png", full_page=True)
        page.get_by_role("navigation", name="Workspace").get_by_role("button", name="Experiments").click()
        select_experiment(page, "queue-empty")
        page.get_by_role("button", name=re.compile(r"^queue-empty · seed")).click()
        result_region(page, "Completed jobs", "0 jobs")
        page.get_by_role("navigation", name="Workspace").get_by_role("button", name="Experiments").click()
        select_experiment(page, "queue-invalid")
        with page.expect_response(lambda response: "/experiment-summary" in response.url) as received:
            page.get_by_role("button", name=re.compile(r"^queue-invalid · seed")).click()
        summary = received.value.json()["data"]
        views = summary["research_views"]
        assert len(views) == 1
        fallback = next(iter(views.values()))
        assert all(section["priority"] == "advanced" for section in fallback["sections"])
        assert all(model["id"] != "not_recorded_key" for model in fallback["models"])
        expect(page.get_by_role("heading", name="queue-invalid", exact=True)).to_be_visible()
        expect(page.get_by_text("All other measurements (3)", exact=True)).to_be_visible()
        assert not page.get_by_text("not_recorded_key").count()
        # The recorded legacy scalar evidence remains accessible.
        other = page.get_by_text("All other measurements (3)", exact=True)
        if not page.get_by_role("region", name="Completed jobs", exact=True).is_visible():
            other.click()
        result_region(page, "Completed jobs", "5 jobs")
        page.screenshot(path=work / "invalid-fallback.png", full_page=True)
        browser.close()

    # Restart the actual server without the installed distribution: recordings
    # remain in the disposable store and must not gain invented domain meaning.
    without_pack = {k: v for k, v in env.items() if k != "PYTHONPATH"}
    with sync_playwright() as pw, server(config, without_pack, base):
        browser = pw.chromium.launch(executable_path=chromium, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(20000)
        connect(page, base, token)
        select_experiment(page, "experiment-queue-repeat")
        page.get_by_role("button", name=re.compile(r"^triple · seed 31")).click()
        expect(page.get_by_role("button", name="Technical evidence", exact=True)).to_be_visible()
        assert not page.get_by_role("region", name="Completed jobs", exact=True).count()
        assert not page.get_by_role("heading", name=QUESTION).count()
        # The missing provider invalidates its cached semantic projection, not
        # the original recording. Both generic timeline and exact metrics load.
        expect(page.locator(".range-scope")).to_contain_text("Full run")
        expect(page.get_by_text("Scenario presentation is unavailable for this recording.", exact=False)).to_be_visible()
        expect(page.locator("#notice")).not_to_contain_text("schema")
        expect(page.locator("#run-context")).not_to_contain_text("Request does not match the documented schema")
        page.get_by_role("button", name="Timeline & decisions", exact=True).click()
        expect(page.locator(".activity-feed .activity-card").first).to_be_visible()
        page.get_by_role("button", name="Technical evidence", exact=True).click()
        expect(page.locator("#metrics")).to_contain_text("completed_jobs")
        expect(page.locator("#artifacts .artifact-row").first).to_be_visible()
        page.screenshot(path=work / "uninstalled-fallback.png", full_page=True)
        browser.close()


def test_independent_domain_boundary(installed: tuple[Path, dict[str, str]]) -> None:
    _, env = installed
    result = subprocess.run([sys.executable, "-c", """
from quorum_queue_repeat import QueueScenario, QueueState, Process
from quorum.core.contracts import CommandEnvelope, Phase
scenario = QueueScenario()
state = QueueState(initial_jobs=5, capacity=3, waiting=2, completed=3, batches=1)
scenario.assert_invariants(state)
def command(actor, jobs):
    return CommandEnvelope(command_id="manual", actor_id=actor, due_time_us=11,
        phase=Phase.ACTION, sequence=0, causal_id=None, kind="queue_repeat.process",
        payload=Process(jobs=jobs))
for actor, jobs in [(None, 1), ("intruder", 1), ("worker", 0), ("worker", -1),
                    ("worker", 3)]:
    assert not scenario.validate(state, command(actor, jobs)).accepted
try:
    command("worker", True)
except ValueError:
    pass
else:
    raise AssertionError("boolean job count accepted")
assert scenario.validate(state, command("worker", 2)).accepted
assert scenario.transition(state, command("worker", 2)).next_state.completed == 5
assert state.waiting == 2 and state.completed == 3
try:
    scenario.view_for(state, "intruder", 10)
except ValueError:
    pass
else:
    raise AssertionError("unauthorized view")
"""], env=env, cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
