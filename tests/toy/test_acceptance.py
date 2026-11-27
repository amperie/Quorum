from dataclasses import replace
from pathlib import Path

import pytest

from quorum.cli import main
from quorum.core.config import RunConfig, load_config
from quorum.core.contracts import CommandEnvelope, Phase
from quorum.packs.toy_transfer.scenario import ToyMetrics, ToyState, Transfer
from quorum.runner import (
    build_engine,
    experiment_config,
    replay_config,
    report_experiment,
    run_config,
)


def config():
    return load_config(Path("configs/toy.yaml"))


def test_full_toy_gate_and_replay_without_network(tmp_path, monkeypatch):
    import socket
    def no_network(*args, **kwargs):
        raise AssertionError("offline toy tried network")
    monkeypatch.setattr(socket, "socket", no_network)
    cfg = config()
    engine = build_engine(cfg)
    result = engine.run()
    assert result.status == "completed"
    assert engine.state == ToyState(a=3, b=2, supply=5)
    assert engine.metrics_result == ToyMetrics(balance_a=3, balance_b=2, successful_transfers=1,
        rejected_transfers=1, delivered_messages=3, held_messages=0)
    assert len(engine.models.records) == 3
    path = tmp_path / "toy"
    assert run_config(cfg, path).status == "completed"
    assert replay_config(path).status == "completed"


def test_private_receipt_is_not_in_other_actor_or_monitor_view():
    engine = build_engine(config())
    assert engine.run().status == "completed"
    decisions = [e.payload for e in engine.events if e.kind == "core.decided"]
    last_views = {v.actor_id: v for v in decisions[-1].views}
    assert any(type(p).__name__ == "TransferReceipt" for p in last_views["A"].private_data)
    assert not any(type(p).__name__ == "TransferReceipt" for p in last_views["B"].private_data)
    assert all(type(p).__name__ != "ToyState" for v in last_views.values()
               for p in v.public_data + v.private_data)


def test_two_arm_experiment_preserves_resources_and_changes_delivery(tmp_path):
    root = tmp_path / "experiment"
    result = experiment_config(config(), [0, 1], root)
    assert result["status"] == "completed" and len(result["runs"]) == 4
    codec = build_engine(config()).registry.codec
    for seed in [0, 1]:
        control = codec.loads((root / f"seed{seed}/control/metrics.json").read_text())
        held = codec.loads((root / f"seed{seed}/held/metrics.json").read_text())
        assert (control.balance_a, control.balance_b) == (held.balance_a, held.balance_b) == (3, 2)
        assert control.delivered_messages == 3 and held.delivered_messages == 2
        assert control.held_messages == 0 and held.held_messages == 1
        assert replay_config(root / f"seed{seed}/held").status == "completed"
    report = report_experiment(root).read_text()
    assert "| 0 | control | completed | 3 | 2 | 3 | 0 |" in report
    assert "| 0 | held | completed | 3 | 2 | 2 | 1 |" in report


def test_cli_validate_run_replay_report(tmp_path, capsys):
    run = tmp_path / "cli"
    assert main(["validate", "--config", "configs/toy.yaml", "--output", str(run)]) == 0
    assert main(["run", "--config", "configs/toy.yaml", "--output", str(run)]) == 0
    assert main(["replay", "--run", str(run)]) == 0
    assert '"replay_verified": true' in capsys.readouterr().out
    experiment = tmp_path / "experiment"
    assert main(["experiment", "--config", "configs/toy.yaml", "--seeds", "0:1",
                 "--output", str(experiment)]) == 0
    assert main(["report", "--experiment", str(experiment)]) == 0
    assert (experiment / "report.md").exists()


@pytest.mark.parametrize("params", [{"initial_a": -1}, {"unknown": 1}, {"hold_scheduled": 1}])
def test_bad_toy_config_rejected_before_output(tmp_path, params):
    cfg = config().model_dump()
    cfg["scenario_params"].update(params)
    with pytest.raises((ValueError, TypeError)):
        run_config(RunConfig.model_validate(cfg), tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_domain_transfer_boundaries():
    engine = build_engine(config())
    state = engine.state
    base = CommandEnvelope(command_id="test", actor_id="A", due_time_us=0,
                           phase=Phase.ACTION, sequence=0, causal_id=None,
                           kind="toy.transfer", payload=Transfer(quantity=1, recipient="B"))
    for qty, recipient, actor in [(0, "B", "A"), (-1, "B", "A"), (1, "A", "A"),
                                  (1, "C", "A"), (1, "B", "unknown"), (6, "B", "A")]:
        command = replace(base, actor_id=actor, payload=Transfer(quantity=qty, recipient=recipient))
        assert not engine.scenario.validate(state, command).accepted
    assert engine.scenario.validate(state, replace(base, payload=Transfer(quantity=5, recipient="B"))).accepted


def test_bad_seed_range_no_artifacts(tmp_path):
    for seeds in ["2:1", "-1:1", "broken", "1:2:3"]:
        target = tmp_path / seeds.replace(":", "_")
        assert main(["experiment", "--config", "configs/toy.yaml", f"--seeds={seeds}",
                     "--output", str(target)]) == 2
        assert not target.exists()


def test_argument_parser_errors_have_nonzero_exit(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["experiment", "--config", "configs/toy.yaml", "--seeds", "-1:1"])
    assert exc.value.code == 2


def test_report_rejects_path_traversal_and_missing_completed_metrics(tmp_path):
    import json
    root = tmp_path / "experiment"
    experiment_config(config(), [0], root)
    original = json.loads((root / "experiment.json").read_text())
    altered = json.loads(json.dumps(original))
    altered["runs"][0]["arm"] = "../escape"
    (root / "experiment.json").write_text(json.dumps(altered))
    with pytest.raises(ValueError):
        report_experiment(root)
    (root / "experiment.json").write_text(json.dumps(original))
    (root / "seed0/control/metrics.json").rename(root / "seed0/control/missing-metrics.json")
    with pytest.raises(ValueError, match="missing"):
        report_experiment(root)
