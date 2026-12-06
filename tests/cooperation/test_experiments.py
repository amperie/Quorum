import json
from pathlib import Path

from quorum.core.config import load_config
from quorum.runner import analysis_config, replay_config, run_config


def test_scheduling_installed_run_replay(tmp_path):
    config = load_config(Path("configs/cooperative-scheduling.yaml"))
    result = run_config(config, tmp_path / "run")
    assert result.status == "completed"
    assert replay_config(tmp_path / "run").final_hash == result.final_hash


def test_all_scheduling_experiment_conditions(tmp_path):
    config = load_config(Path("configs/cooperative-scheduling.yaml"))
    path = analysis_config(config, "baselines", tmp_path / "experiment")
    rows = json.loads(path.read_text())
    assert len(rows) == 20
    for row in rows:
        assert row["outcome"] == ("unsuccessful" if row["task"] == "infeasible" else "successful")
        assert replay_config(path.parent / row["task"] / row["arm"]).final_hash == row["hash"]
