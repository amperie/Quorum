import json

import pytest
from pydantic import ValidationError

from quorum.core.contracts import RunResult
from quorum.core.experiments import ArmSpec, ExperimentSpec, run_experiment
from quorum.core.randomness import stream


def spec():
    return ExperimentSpec(
        base_config={"engine": {"seed": 0}, "account": {"cash": 5}, "flag": False},
        arms=[ArmSpec(arm_id="control"), ArmSpec(arm_id="held", overrides={"flag": True})],
        seeds=[0, 1],
    )


def test_arms_are_fresh_and_share_exogenous_draws(tmp_path):
    calls = []
    def run(config, episode, run_id, output):
        calls.append((config["account"]["cash"], episode, run_id, config["flag"],
                      stream(config["engine"]["seed"], episode, "noise", "A", 0).random()))
        config["account"]["cash"] = -100
        return RunResult(status="completed", final_hash=run_id, processed_events=0)
    manifest = run_experiment(spec(), tmp_path / "experiment", run)
    assert manifest["status"] == "completed"
    assert len(calls) == 4
    assert all(call[0] == 5 for call in calls)
    assert calls[0][4] == calls[1][4]
    assert calls[2][4] == calls[3][4]
    assert calls[0][2] != calls[1][2]
    assert calls[0][3] is False and calls[1][3] is True


def test_failed_arm_is_not_dropped_and_other_runs_continue(tmp_path):
    def run(config, episode, run_id, output):
        if config["flag"]:
            raise RuntimeError("intentional failed arm")
        return RunResult(status="completed", final_hash="ok", processed_events=0)
    output = tmp_path / "experiment"
    manifest = run_experiment(spec(), output, run)
    assert manifest["status"] == "failed"
    assert [r["status"] for r in manifest["runs"]] == ["completed", "failed", "completed", "failed"]
    assert json.loads((output / "experiment.json").read_text()) == manifest


def test_unknown_overrides_fail_before_creating_output(tmp_path):
    cfg = spec()
    cfg.arms[1].overrides["unknown"] = 1
    with pytest.raises(ValueError, match="unknown override"):
        run_experiment(cfg, tmp_path / "invalid", lambda *args: None)
    assert not (tmp_path / "invalid").exists()


def test_invalid_arms_seeds_and_output_protection(tmp_path):
    for kwargs in [{"seeds": [True]}, {"seeds": [1, 1]}, {"arms": []},
                   {"arms": [ArmSpec(arm_id="x"), ArmSpec(arm_id="x")]}]:
        with pytest.raises(ValidationError):
            ExperimentSpec.model_validate({**spec().model_dump(), **kwargs})
    with pytest.raises(ValidationError):
        ArmSpec(arm_id="../escape")
    with pytest.raises(FileExistsError):
        run_experiment(spec(), tmp_path, lambda *args: None)


def test_arm_seed_override_is_rejected_not_silently_ignored(tmp_path):
    cfg = spec()
    cfg.arms[1].overrides["engine"] = {"seed": 99}
    with pytest.raises(ValueError, match="paired episode seed"):
        run_experiment(cfg, tmp_path / "invalid", lambda *args: None)
    assert not (tmp_path / "invalid").exists()
