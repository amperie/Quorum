"""Run through tests.run_services for real PostgreSQL/MinIO acceptance."""
import json
from pathlib import Path
from time import perf_counter

from quorum.core.config import load_config
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from tests.cooperative.test_analysis_ui import (
    test_compact_queries_and_analysis_filters as check_queries,
)
from tests.profile_cooperative_browser import inspect


def test_remote_cooperative_analysis_and_browser(remote_backend, monkeypatch, tmp_path):
    started = perf_counter()
    result = EngineRuns(remote_backend).execute(load_config(Path("configs/cooperative.yaml")))
    elapsed = perf_counter() - started
    assert result["status"] == "completed"
    assert EngineReplay(remote_backend).replay(result["run_id"])["replay_verified"]
    with monkeypatch.context() as scoped:
        check_queries((remote_backend, result["run_id"]), scoped)
    inspect(remote_backend, result["run_id"], tmp_path, verify=True)
    (tmp_path / "execution.json").write_text(json.dumps({"seconds": elapsed, "timing": result["timing"]}, indent=2))
