from copy import deepcopy
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.core.models import ModelGateway
from quorum.core.recording import IncompleteRunError, IntegrityError
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    with create_backend(StorageConfig(file={"root": tmp_path_factory.mktemp("replay")})) as storage:
        result = EngineRuns(storage).execute(load_config(Path("configs/toy.yaml")))
        yield storage, result


def test_exact_reset_replay_never_calls_a_provider(recorded, monkeypatch):
    storage, original = recorded
    monkeypatch.setattr(ModelGateway, "_call", lambda *args: (_ for _ in ()).throw(AssertionError("provider called")))
    result = EngineReplay(storage).replay(original["run_id"])
    assert result["replay_verified"] and result["final_hash"] == original["final_hash"]


def test_retry_diagnostics_persist_and_replay_without_dispatch(tmp_path, monkeypatch):
    from quorum.core.model_errors import ProviderFailure
    from quorum.core.models import FakeAdapter

    cfg = load_config(Path("configs/toy.yaml"))
    cfg = cfg.model_copy(update={"engine": cfg.engine.model_copy(update={"model_budget":
        cfg.engine.model_budget.model_copy(update={"max_retries": 1, "max_calls": 10,
            "max_tokens": 100000, "retry_base_seconds": 0.0, "retry_max_seconds": 0.0})})})
    original = FakeAdapter.complete
    attempts = []
    def complete(self, request, timeout):
        attempts.append(request)
        if len(attempts) == 1:
            raise ProviderFailure("server_error", True, http_status=503)
        return original(self, request, timeout)
    monkeypatch.setattr(FakeAdapter, "complete", complete)
    with create_backend(StorageConfig(file={"root": tmp_path / "retry"})) as storage:
        result = EngineRuns(storage).execute(cfg)
        assert result["status"] == "completed"
        rows = storage.read_model_calls(result["run_id"])
        failed = next(row for row in rows if row["status"] == "provider_error")
        assert failed["error_json"]["http_status"] == 503
        assert failed["duration_ms"] is not None
        assert len(rows) == len(attempts) == 4
        monkeypatch.setattr(FakeAdapter, "complete", lambda *args: pytest.fail("dispatch during replay"))
        assert EngineReplay(storage).replay(result["run_id"])["replay_verified"]


@pytest.mark.parametrize("fault", ["commit", "missing_model", "event", "unfinished", "artifact"])
def test_replay_rejects_incomplete_or_changed_evidence(recorded, monkeypatch, fault):
    storage, original = recorded
    if fault == "commit":
        read = storage.read_commits
        def corrupt(id):
            rows = deepcopy(read(id))
            rows[-1]["state_hash"] = "changed"
            return rows
        monkeypatch.setattr(storage, "read_commits", corrupt)
    elif fault == "missing_model":
        read = storage.read_model_calls
        monkeypatch.setattr(storage, "read_model_calls", lambda id: read(id)[:-1])
    elif fault == "event":
        read = storage.read_events
        def corrupt(query):
            page = read(query)
            if page.items:
                page.items[0]["payload_json"] = {"changed": True}
            return page
        monkeypatch.setattr(storage, "read_events", corrupt)
    elif fault == "unfinished":
        read = storage.get_run
        monkeypatch.setattr(storage, "get_run", lambda id: {**read(id), "status": "incomplete"})
    else:
        read, identify = storage.read_artifact, storage.get_artifact
        monkeypatch.setattr(storage, "read_artifact", lambda id: b"changed" if identify(id).logical_name == "summary.md" else read(id))
    with pytest.raises((IntegrityError, IncompleteRunError)):
        EngineReplay(storage).replay(original["run_id"])


def test_replay_rejects_different_implementation(recorded, monkeypatch):
    storage, original = recorded
    monkeypatch.setattr("quorum.core.recording.replay_fingerprint", lambda: "different")
    with pytest.raises(IntegrityError, match="fingerprint"):
        EngineReplay(storage).replay(original["run_id"])


def test_failed_run_replays_as_failed(tmp_path):
    from quorum.core.config import RunConfig
    data = load_config(Path("configs/toy.yaml")).model_dump()
    data["engine"]["max_events"] = 1
    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        original = EngineRuns(storage).execute(RunConfig.model_validate(data))
        replay = EngineReplay(storage).replay(original["run_id"])
        assert replay["replay_verified"] and replay["status"] == "failed"
        assert replay["final_hash"] == original["final_hash"]


def test_incremental_state_identity_persists_and_replays(tmp_path, monkeypatch):
    config = load_config(Path("configs/toy.yaml"))
    config = config.model_copy(update={"engine": config.engine.model_copy(update={"state_identity": "merkle-v1"})})
    with create_backend(StorageConfig(file={"root": tmp_path / "incremental"})) as store:
        result = EngineRuns(store).execute(config)
        assert result["status"] == "completed"
        assert result["final_hash"].startswith("merkle-v1:")
        monkeypatch.setattr(ModelGateway, "_call", lambda *args: pytest.fail("provider called during replay"))
        replay = EngineReplay(store).replay(result["run_id"])
        assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
