"""Framework acceptance through fresh-process CLI entry points and persisted evidence."""
import json
import shutil

import pytest
from support import Evidence, config, read_json


def test_cli_determinism_private_views_model_records_and_no_overwrite(e2e):
    data = config("toy.yaml")
    first = e2e.run(data)
    second = e2e.run(data, "repeat")
    assert first.manifest["result"] == second.manifest["result"]
    for name in ("commits.jsonl", "events.jsonl", "model_calls.jsonl", "metrics.json"):
        assert (first.path / name).read_bytes() == (second.path / name).read_bytes()
    metrics = first.codec.loads((first.path / "metrics.json").read_text())
    assert (metrics.balance_a, metrics.balance_b) == (3, 2)
    assert (metrics.successful_transfers, metrics.rejected_transfers) == (1, 1)
    assert len(first.models) == 3 and all(r.result.status == "success" for r in first.models)
    assert len({r.request.key for r in first.models}) == 3
    decisions = [e.payload for e in first.events if e.kind == "core.decided"]
    assert len(decisions) == 3
    views = {v.actor_id: v for v in decisions[-1].views}
    assert any(type(v).__name__ == "TransferReceipt" for v in views["A"].private_data)
    assert not any(type(v).__name__ == "TransferReceipt" for v in views["B"].private_data)
    before = {p.name: p.read_bytes() for p in first.path.iterdir()}
    e2e.command("run", "--config", e2e.root / "run-input.yaml", "--output", first.path, expected=2)
    assert before == {p.name: p.read_bytes() for p in first.path.iterdir()}


@pytest.mark.parametrize("end", [1, 10, 20, 30])
def test_half_open_horizon_and_same_time_phase_order(e2e, end):
    data = config("toy.yaml")
    data["engine"]["end_time_us"] = end
    run = e2e.run(data)
    decisions = [c.command.due_time_us for c in run.commits if c.command.kind == "core.decide"]
    assert decisions == list(range(0, end, 10))
    delivered = [e.time_us for e in run.events if e.kind == "core.delivered"]
    assert all(t < end for t in delivered)


@pytest.mark.parametrize("change", ["unknown_scenario", "unknown_setting", "negative_seed", "duplicate_actor", "wrong_type"])
def test_invalid_configuration_creates_no_run(e2e, change):
    data = config("toy.yaml")
    if change == "unknown_scenario":
        data["scenario"] = "missing"
    elif change == "unknown_setting":
        data["scenario_params"]["typo"] = 1
    elif change == "negative_seed":
        data["engine"]["seed"] = -1
    elif change == "duplicate_actor":
        data["actors"].append(data["actors"][0])
    else:
        data["engine"]["end_time_us"] = "30"
    output = e2e.root / "invalid"
    source = e2e.input(data)
    e2e.command("run", "--config", source, "--output", output, expected=2)
    assert not output.exists()


def test_failed_run_keeps_evidence_and_replays_as_failed(e2e):
    data = config("toy.yaml")
    data["engine"]["max_events"] = 3
    run = e2e.run(data, expected=1)
    assert run.manifest["status"] == "failed"
    assert "max_events" in run.manifest["result"]["fields"]["error"]
    assert len(run.commits) == 3


def test_budget_exhaustion_records_no_dispatch_and_retains_simulation(e2e):
    data = config("toy.yaml")
    data["engine"]["model_budget"].update(max_calls=0, max_tokens=0)
    run = e2e.run(data)
    assert len(run.models) == 3
    assert all(not r.dispatched and r.charged_tokens == 0 and r.result.status == "budget_exhausted"
               for r in run.models)


def test_paired_batch_independence_and_report(e2e):
    source = e2e.input(config("toy.yaml"))
    output = e2e.root / "paired"
    e2e.command("experiment", "--config", source, "--seeds", "0:3", "--output", output)
    manifest = read_json(output / "experiment.json")
    assert manifest["status"] == "completed" and len(manifest["runs"]) == 6
    for seed in range(3):
        metrics = {}
        for arm in ("control", "held"):
            run = Evidence(output / f"seed{seed}" / arm)
            run.check()
            e2e.replay(run)
            metrics[arm] = run.codec.loads((run.path / "metrics.json").read_text())
            assert metrics[arm].balance_a + metrics[arm].balance_b == 5
        assert metrics["control"].delivered_messages - metrics["held"].delivered_messages == 1
        assert metrics["held"].held_messages == 1
    e2e.command("report", "--experiment", output)
    assert (output / "report.md").read_text().count("| completed |") == 6


@pytest.mark.parametrize("target", ["journal", "truncated", "result", "config", "status", "unfinished", "missing"])
def test_cli_rejects_corruption_without_rewriting_artifacts(e2e, target):
    run = e2e.run(config("toy.yaml"))
    altered = e2e.root / "altered"
    shutil.copytree(run.path, altered)
    if target in {"journal", "truncated"}:
        path = altered / "commits.jsonl"
        raw = path.read_bytes()
        path.write_bytes(raw[:-3] if target == "truncated" else raw.replace(b'"index":0', b'"index":9', 1))
    elif target in {"status", "unfinished"}:
        path = altered / "manifest.json"
        manifest = read_json(path)
        manifest["status"] = "failed" if target == "status" else "running"
        path.write_text(json.dumps(manifest), encoding="utf-8")
    elif target == "missing":
        (altered / "events.jsonl").unlink()
    else:
        path = altered / ("result.json" if target == "result" else "resolved_config.json")
        path.write_text("{}", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in altered.iterdir()}
    result = e2e.command("replay", "--run", altered, expected=2)
    assert "replay_verified" not in result.stdout
    assert before == {p.name: p.read_bytes() for p in altered.iterdir()}



def test_subprocess_network_guard_is_active(e2e):
    result = e2e.command("network-probe", driver=True, expected=1)
    assert "E2E network access forbidden" in result.stderr
