import json
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.timing import TimedStorage
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Owner


def test_storage_timing_includes_failures_without_swallowing_them(monkeypatch):
    class Broken:
        def read(self):
            raise ValueError("failed")

    clock = iter([1.0, 3.0])
    monkeypatch.setattr("quorum.services.timing.perf_counter", lambda: next(clock))
    timed = TimedStorage(Broken())
    with pytest.raises(ValueError):
        timed.read()
    assert timed.report() == {"storage_seconds": 2.0,
                              "storage_operations": {"read": {"seconds": 2.0, "calls": 1}}}


def test_timing_is_separate_from_exact_replay_evidence(tmp_path, caplog):
    caplog.set_level("INFO", logger="quorum.progress")
    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        result = EngineRuns(storage).execute(load_config(Path("configs/toy.yaml")))
        timing = result["timing"]
        assert timing["storage_operations"]["commit_transition"]["calls"] > 0
        assert timing["simulation_recording_seconds"] >= 0
        assert timing["simulation_compute_seconds"] >= 0
        assert timing["rate_limit_wait_seconds"] == 0
        assert timing["provider_request_seconds"] >= 0
        assert timing["finalization_seconds"] >= 0
        assert timing["total_seconds"] == pytest.approx(sum(timing[k] for k in
            ("storage_seconds", "model_seconds", "retry_wait_seconds", "other_seconds")))
        artifact = next(a for a in storage.list_artifacts(Owner(kind="run", id=result["run_id"]))
                        if a.logical_name == "timing.json")
        assert json.loads(storage.read_artifact(artifact.id)) == timing
        replay = EngineReplay(storage).replay(result["run_id"])
        assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
        assert replay["timing"]["total_seconds"] >= replay["timing"]["storage_seconds"]
        assert "Simulation: starting" in caplog.text
        assert "ingestion finished" in caplog.text
        assert "Replay: simulation finished" in caplog.text
