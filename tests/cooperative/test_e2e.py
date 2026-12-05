import json
import subprocess
import sys
from pathlib import Path

from quorum.core.config import load_config
from quorum.runner import analysis_config, replay_config


def test_cli_run_replay_and_artifact_tampering(tmp_path):
    output = tmp_path / "cli-run"
    for args in (["validate", "--config", "configs/cooperative.yaml", "--output", str(output)],
                 ["run", "--config", "configs/cooperative.yaml", "--output", str(output)],
                 ["replay", "--run", str(output)]):
        result = subprocess.run([sys.executable, "-m", "quorum", *args], capture_output=True, text=True)
        assert result.returncode == 0, result.stdout + result.stderr
    data = json.loads((output / "cooperative.json").read_text())
    assert data["outcome"] == "successful"
    assert len(data["candidates"]) == 6
    (output / "cooperative.html").write_text("changed", encoding="utf-8")
    result = subprocess.run([sys.executable, "-m", "quorum", "replay", "--run", str(output)],
                            capture_output=True, text=True)
    assert result.returncode != 0


def test_all_baselines_and_replays(tmp_path):
    output = tmp_path / "baselines"
    report = analysis_config(load_config(Path("configs/cooperative.yaml")), "baselines", output)
    assert report.is_file()
    rows = json.loads((output / "baselines.json").read_text())
    assert len(rows) == 20
    for row in rows:
        assert replay_config(output / row["task"] / row["arm"]).final_hash == row["hash"]
        assert row["outcome"] == ("unsuccessful" if row["task"] == "infeasible" else "successful")
    revision = [r for r in rows if r["task"] == "revision"]
    assert all(r["revisions"] == 1 for r in revision)
    assert all(r["makespan"] == 8 for r in revision)


def test_file_storage_ingestion_and_replay(tmp_path):
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.engine_runs import EngineRuns
    from quorum.storage import StorageConfig, create_backend

    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        result = EngineRuns(store).execute(load_config(Path("configs/cooperative.yaml")))
        assert result["status"] == "completed"
        assert EngineReplay(store).replay(result["run_id"])["replay_verified"]
