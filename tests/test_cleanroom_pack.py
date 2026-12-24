"""Installed external pack acceptance: separate distribution, real CLI and explorer."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "tests/fixtures/cleanroom_pack"
PROFILE = PACK / "minimal.yaml"
COUNTER = ROOT / "examples/counter-pack"
STANDARD = {"damaged_missed": 2, "intact_isolated": 1, "assessed": 6, "loss_points": 7, "unassessed": 0}
CAUTIOUS = {"damaged_missed": 1, "intact_isolated": 2, "assessed": 6, "loss_points": 5, "unassessed": 0}


@pytest.fixture(scope="module")
def installation(tmp_path_factory):
    root = tmp_path_factory.mktemp("seed-triage-installed")
    target = root / "site"
    uv = shutil.which("uv")
    if uv is None:
        pytest.fail("uv is required to build and install the independent wheel")
    result = subprocess.run(
        [uv, "pip", "install", "--offline", "--no-deps", "--python", sys.executable,
         "--target", str(target), str(PACK), str(COUNTER)],
        cwd=ROOT, capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    # Only this process environment exposes the installed fixture distribution.
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(target), os.environ.get("PYTHONPATH", "")))}
    return root, env


def cli(env, *arguments, success=True):
    result = subprocess.run(
        [sys.executable, "-m", "quorum", *map(str, arguments)], cwd=ROOT,
        env=env, capture_output=True, text=True, timeout=90,
    )
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    return result


def last_json(result):
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_external_directory_record_replay_and_scope(installation):
    root, env = installation
    output = root / "directory"
    assert last_json(cli(env, "validate", "--config", PROFILE, "--output", output))["valid"]
    assert last_json(cli(env, "run", "--config", PROFILE, "--output", output))["status"] == "completed"
    metrics = json.loads((output / "metrics.json").read_text())["fields"]
    assert metrics == STANDARD
    assert json.loads((output / "seed-triage-outcomes.json").read_text()) == {"schema_version": 1, **STANDARD}
    replay = last_json(cli(env, "replay", "--run", output))
    assert replay["replay_verified"] is True
    assert (output / "model_calls.jsonl").read_text() == ""
    events = [json.loads(line)["fields"] for line in (output / "events.jsonl").read_text().splitlines()]
    decisions = [e for e in events if e["kind"] == "core.decided"]
    assert [e["time_us"] for e in decisions] == [0, 1_000_000, 2_000_000]
    expected = {"north": [0, 1, 2], "south": [1, 2, 0]}
    for index, event in enumerate(decisions):
        views = event["payload"]["fields"]["views"]["tuple"]
        assert len(views) == 2
        for encoded in views:
            view = encoded["fields"]
            actor = view["actor_id"]
            assert view["public_data"] == {"tuple": []}
            actual = view["private_data"]["tuple"]
            assert len(actual) == 1
            assert actual[0]["fields"] == {"packet_id": f"{actor}-{index+1}", "score": expected[actor][index]}
    samples = [e["payload"]["fields"]["samples"]["tuple"][0]["fields"]
               for e in events if e["kind"] == "core.round_metrics"]
    assert [s["value"] for s in samples] == [0, 0, 1]
    assert all(s["key"] == "seed_triage.cumulative_misses" for s in samples)
    assert len([e for e in events if e["kind"] == "seed_triage.assessed"]) == 6

    # No installed provider in an otherwise identical fresh Python process:
    # historical recording remains, but execution/replay cannot discover it.
    clean_env = {**env, "PYTHONPATH": os.environ.get("PYTHONPATH", "")}
    cli(clean_env, "validate", "--config", PROFILE, "--output", root / "absent", success=False)


def test_invalid_config_and_presentation_schema(installation):
    root, env = installation
    invalid = yaml.safe_load(PROFILE.read_text())
    invalid["scenario_params"]["threshold"] = 3
    invalid_path = root / "invalid.yaml"
    invalid_path.write_text(yaml.safe_dump(invalid))
    output = root / "invalid-output"
    cli(env, "run", "--config", invalid_path, "--output", output, success=False)
    assert not output.exists()
    code = """
from pydantic import ValidationError
from quorum.core.research_presentation import ViewDefinition
for invalid in (
    {"question": "test", "intent": "seed_triage.arbitrary_widget"},
    {"question": "test", "primary_metric": "assessed", "context_metrics": ["assessed"]},
    {"question": "test", "context_metrics": ["a", "b", "c", "d", "e"]},
):
    try:
        ViewDefinition.model_validate(invalid)
    except ValidationError:
        continue
    raise AssertionError("Invalid declaration accepted: " + repr(invalid))
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@contextmanager
def explorer(env: dict[str, str], config: Path, log: Path, port: int):
    with log.open("wb") as stream:
        process = subprocess.Popen(
            [sys.executable, "-m", "quorum", "ui", "serve", "--config", str(config)],
            cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT,
        )
        try:
            url = f"http://127.0.0.1:{port}"
            for _ in range(300):
                if process.poll() is not None:
                    pytest.fail(f"Explorer stopped: {log.read_text()}")
                try:
                    with urlopen(url, timeout=1):
                        break
                except (OSError, URLError):
                    time.sleep(0.1)
            else:
                pytest.fail("Explorer did not become ready")
            yield url
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def test_external_file_store_browser_comparison_and_fallback(installation):
    from playwright.sync_api import expect, sync_playwright

    root, env = installation
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = root / "deployment.yaml"
    config.write_text(yaml.safe_dump({
        "web": {"host": "127.0.0.1", "port": port, "log_file": "ui.log"},
        "storage": {"backend": "file", "secrets_file": ".env",
                    "file": {"root": "disposable-store"}},
    }))
    token = "seed-triage-fixture-local-token-for-offline-tests"
    (root / ".env").write_text(f"QUORUM_EXPLORER_TOKEN={token}\n")
    result = cli(env, "store", "experiment", "--config", PROFILE,
                 "--seeds", "31:32", "--storage-config", config)
    experiment = last_json(result)
    runs = {item["arm"]: item for item in experiment["runs"]}
    assert runs.keys() == {"standard", "cautious"}
    for run in runs.values():
        assert run["status"] == "completed"
        replay = last_json(cli(env, "store", "replay", "--run", run["run_id"], "--storage-config", config))
        assert replay["replay_verified"] and replay["final_hash"] == run["result_hash"]

    # Persist a valid science run whose presentation intentionally refers to an
    # undeclared metric; browser must fall back, never display a fabricated answer.
    invalid = yaml.safe_load(PROFILE.read_text())
    invalid["scenario"] = "seed_triage_bad_view"
    invalid["run_id"] = "invalid-declaration"
    invalid_path = root / "invalid-declaration.yaml"
    invalid_path.write_text(yaml.safe_dump(invalid))
    assert last_json(cli(env, "store", "run", "--config", invalid_path,
                         "--storage-config", config))["status"] == "completed"

    partial = yaml.safe_load(PROFILE.read_text())
    partial["run_id"] = "partial-triage"
    partial["engine"]["max_events"] = 2
    partial_path = root / "partial-triage.yaml"
    partial_path.write_text(yaml.safe_dump(partial))
    failed = last_json(cli(env, "store", "run", "--config", partial_path,
                           "--storage-config", config, success=False))
    assert failed["status"] == "failed" and "max_events" in failed["error"]
    old = last_json(cli(env, "store", "run", "--config", COUNTER / "counter.yaml",
                        "--storage-config", config))
    assert old["status"] == "completed"

    with sync_playwright() as p:
        options: dict[str, Any] = {"args": ["--no-sandbox"]}
        executable = os.environ.get("QUORUM_CHROMIUM_EXECUTABLE")
        if executable:
            options["executable_path"] = executable
        browser = p.chromium.launch(**options)

        def open_workspace(url):
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(url)
            page.get_by_label("Explorer access token").fill(token)
            page.get_by_role("button", name="Connect to workspace").click()
            expect(page.get_by_role("heading", name="Experiments", exact=True)).to_be_visible(timeout=15_000)
            return page

        def open_experiment(page):
            page.get_by_role("button", name="experiment-seed-triage-fixture", exact=True).click()
            page.get_by_role("button", name="Runs", exact=True).click()
            expect(page.get_by_text("2 runs loaded", exact=True)).to_be_visible(timeout=15_000)

        def run_button(page, arm):
            return page.get_by_role("button", name=re.compile(f"^{arm} · seed 31 · [0-9a-f]{{8}}$"))

        with explorer(env, config, root / "server.log", port) as url:
            page = open_workspace(url)
            errors = []
            responses = []

            def record_response(response):
                responses.append(response.url)

            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("response", record_response)
            page.get_by_role("button", name="experiment-seed-triage-fixture", exact=True).click()
            page.get_by_role("button", name="One repetition", exact=True).click(timeout=15_000)
            expect(page.get_by_text("Cautious minus standard: -1 damaged packets missed.", exact=True)).to_be_visible(timeout=15_000)
            expect(page.get_by_role("heading", name="experiment-seed-triage-fixture", exact=True)).to_be_visible(timeout=15_000)
            page.screenshot(path=str(root / "pack-comparison.png"))
            page.get_by_role("button", name="Runs", exact=True).click()
            expect(page.get_by_text("2 runs loaded", exact=True)).to_be_visible(timeout=15_000)
            run_button(page, "standard").click()
            expect(page.get_by_text("Damaged packets missed", exact=True)).to_be_visible(timeout=15_000)
            expect(page.get_by_text("2 packets", exact=True)).to_be_visible()
            expect(page.get_by_text(re.compile(r"^1 packets?$"))).to_be_visible()
            expect(page.get_by_text("6 packets", exact=True)).to_be_visible()
            expect(page.get_by_text("7 points", exact=True)).to_be_visible()
            page.screenshot(path=str(root / "standard.png"))
            summary_urls = [u for u in responses if "/metrics?" in u or "/metric-definitions?" in u]
            assert not summary_urls
            page.get_by_text("All other measurements (1)", exact=True).press("Enter")
            expect(page.get_by_text("Unassessed packets", exact=True)).to_be_visible()
            expect(page.get_by_text("0 packets", exact=True)).to_be_visible()
            page.get_by_text("Definition & evidence", exact=True).first.press("Enter")
            expect(page.get_by_text("Assessed damaged packets left in the archive. Fewer is better.", exact=True)).to_be_visible()
            with page.expect_response(lambda response: "/metrics?" in response.url) as exact_response:
                page.get_by_role("button", name="Inspect recorded metric").click()
            assert f"/runs/{runs['standard']['run_id']}/metrics?" in exact_response.value.url
            expect(page.get_by_text("Exact recorded measurement", exact=True)).to_be_visible()
            expect(page.get_by_text("damaged_missed", exact=True)).to_be_visible()
            page.screenshot(path=str(root / "metric-evidence.png"))

            page.get_by_role("button", name="Charts", exact=True).click()
            page.get_by_role("button", name="Show recorded charts").click()
            with page.expect_response(lambda response: "/metric-series?" in response.url) as series_response:
                page.get_by_role("combobox", name="Chart series").select_option(label="Damage misses before decision")
            series = series_response.value.json()["data"]
            assert series["codec"] == "quorum.metric-series.v2"
            assert [(point["time_us"], point["value"]) for point in series["points"]] == [
                ("0", 0), ("1000000", 0), ("2000000", 1),
            ]
            assert all(point["source_run_id"] == runs["standard"]["run_id"] and point["event_id"]
                       for point in series["points"])
            expect(page.get_by_text("3/3 recorded points · all points shown", exact=True)).to_be_visible()
            page.screenshot(path=str(root / "round-chart.png"))
            page.get_by_role("button", name="Timeline & decisions", exact=True).click()
            page.get_by_role("button", name="Round 1 Agent decision", exact=True).click(timeout=15_000)
            page.get_by_role("button", name="Recorded observations for north").click(timeout=15_000)
            expect(page.get_by_text("Recorded event · Private assay", exact=True)).to_be_visible()
            expect(page.get_by_text("Assay score", exact=True)).to_be_visible()
            expect(page.get_by_text("north-1", exact=True)).to_be_visible()
            page.screenshot(path=str(root / "north-view.png"))
            page.get_by_role("button", name="Close detail").click()
            page.get_by_role("button", name="Back to runs").click()
            page.get_by_role("checkbox", name=re.compile(r"^Select standard · seed 31")).check()
            page.get_by_role("checkbox", name=re.compile(r"^Select cautious · seed 31")).check()
            page.get_by_role("button", name="Compare selected 2").click()
            expect(page.get_by_text("Recorded final outcomes", exact=True)).to_be_visible(timeout=15_000)
            for name, before, after, delta, units in (
                ("Damaged packets missed", 2, 1, -1, "packets"), ("Illustrative triage loss", 7, 5, -2, "points"),
                ("Unassessed packets", 0, 0, 0, "packets"), ("Intact packets isolated", 1, 2, 1, "packets"),
            ):
                row = page.get_by_role("row").filter(has=page.get_by_role("rowheader", name=name, exact=True))
                expect(row.get_by_role("cell")).to_have_text([re.compile(fr"^{n} {units.rstrip('s')}s?$") for n in (before, after, delta)])
            page.screenshot(path=str(root / "comparison.png"))
            page.get_by_role("button", name="Close comparison").click()
            run_button(page, "cautious").click()
            expect(page.get_by_text("5 points", exact=True)).to_be_visible(timeout=15_000)
            expect(page.get_by_text(re.compile(r"^1 packets?$"))).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 844})
            expect(page.get_by_text("Summarizing recorded evidence…", exact=True)).to_have_count(0, timeout=15_000)
            expect(page.get_by_text("Loading recorded data…", exact=True)).to_have_count(0, timeout=15_000)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(root / "cautious-mobile.png"), full_page=True)
            page.set_viewport_size({"width": 1440, "height": 900})
            page.get_by_role("button", name="All runs", exact=True).click()
            page.get_by_role("button", name=re.compile(r"^invalid-declaration(?: · invalid-declaration)? · seed 31")).click()
            expect(page.get_by_text("All other measurements (5)", exact=True)).to_be_visible(timeout=15_000)
            expect(page.get_by_text("Unsupported declared primary", exact=True)).to_have_count(0)
            expect(page.get_by_text("not_a_recorded_metric", exact=True)).to_have_count(0)
            expect(page.get_by_text("2 packets", exact=True)).to_be_visible()
            page.screenshot(path=str(root / "invalid-declaration-fallback.png"))
            page.get_by_role("button", name="All runs", exact=True).click()
            page.get_by_role("button", name=re.compile(r"^partial-triage(?: · partial-triage)? · seed 31")).click()
            expect(page.get_by_text("Damaged packets missed", exact=True)).to_be_visible(timeout=15_000)
            expect(page.get_by_text("Run is failed; a completed run is required for final outcomes.", exact=True)).to_have_count(5)
            expect(page.get_by_text("0 packets", exact=True)).to_have_count(0)
            page.screenshot(path=str(root / "partial-failed.png"))
            page.get_by_role("button", name="All runs", exact=True).click()
            page.get_by_role("button", name=re.compile(r"^counter-example(?: · counter-example)? · seed")).click()
            expect(page.get_by_role("button", name="Technical evidence", exact=True)).to_be_visible(timeout=15_000)
            expect(page.get_by_text("Damaged packets missed", exact=True)).to_have_count(0)
            page.screenshot(path=str(root / "unchanged-counter.png"))
            assert not errors
            page.close()
        # Start a second process with the fixture distribution absent. Historical
        # data remain discoverable without presenting an invented domain answer.
        clean_env = {**env, "PYTHONPATH": os.environ.get("PYTHONPATH", "")}
        with explorer(clean_env, config, root / "server-uninstalled.log", port) as url:
            page = open_workspace(url)
            open_experiment(page)
            run_button(page, "standard").click()
            expect(page.get_by_role("button", name="Technical evidence", exact=True)).to_be_visible(timeout=15_000)
            expect(page.get_by_text("Damaged packets missed", exact=True)).to_have_count(0)
            page.screenshot(path=str(root / "uninstalled-fallback.png"))
            page.close()
        browser.close()
