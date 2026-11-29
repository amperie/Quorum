from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.runner import build_engine
from quorum.services.engine_recording import BackendRecorder
from quorum.storage import StorageConfig, create_backend
from tests.storage_contract import seed


@pytest.fixture
def recording(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        _, _, run = seed(storage)
        engine = build_engine(load_config(Path("configs/toy.yaml")))
        recorder = BackendRecorder(storage, run.id, engine)
        yield storage, run, engine, recorder


def test_existing_engine_records_model_calls_before_their_commits(recording):
    storage, run, engine, recorder = recording
    assert engine.run().status == "completed"
    commits = storage.read_commits(run.id)
    assert len(commits) == len(engine.commits) + 1
    assert len(storage.read_model_calls(run.id)) == len(engine.models.records) == 3
    assert len([id for c in commits for id in c["model_call_ids"]]) == 3
    for stored, actual in zip(commits[1:], engine.commits):
        assert engine.registry.codec.decode(stored["record_json"]["engine_commit"]) == actual
    assert recorder.initial_hash == commits[0]["state_hash"]


def test_progress_uses_readable_time_without_rounding_recorded_clock(recording, monkeypatch, caplog):
    from types import SimpleNamespace

    storage, _, _, recorder = recording
    batches = []
    def capture(batch, **kwargs):
        batches.append(batch)
        return SimpleNamespace(state="succeeded", result={"record_hash": "hash", "revision": 1})
    monkeypatch.setattr(storage, "commit_transition", capture)
    recorder.sequence = 99
    with caplog.at_level("INFO", logger="quorum.progress"):
        recorder._commit({}, "hash", 90000001, 0, [])
    assert "simulated time 1.5 minutes" in caplog.text
    assert batches[0].sim_time_us == 90000001


def test_lost_commit_ack_does_not_execute_engine_transition_twice(recording, monkeypatch):
    storage, run, engine, _ = recording
    original = storage.commit_transition
    lost = set()
    def commit(batch, *, key):
        receipt = original(batch, key=key)
        if key not in lost:
            lost.add(key)
            raise OSError("lost reply")
        return receipt
    monkeypatch.setattr(storage, "commit_transition", commit)
    assert engine.run().status == "completed"
    assert len(storage.read_commits(run.id)) == len(engine.commits) + 1
    assert engine.state.a == 3 and engine.state.b == 2


def test_failed_store_write_preserves_engine_queue_and_state(recording, monkeypatch):
    storage, run, engine, recorder = recording
    before = engine.snapshot()
    monkeypatch.setattr(storage, "commit_transition", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("offline")))
    assert engine.run().status == "failed"
    assert engine.snapshot() == before
    assert recorder.failed
    assert len(storage.read_commits(run.id)) == 1


def test_model_recording_failure_stops_before_consumption(recording, monkeypatch):
    storage, run, engine, recorder = recording
    monkeypatch.setattr(storage, "record_model_call", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("offline")))
    assert engine.run().status == "failed"
    assert engine.models.records == []
    assert recorder.failed
    assert storage.read_model_calls(run.id) == []


def test_lost_model_ack_reuses_result_and_keeps_raw_events_private(recording, monkeypatch):
    from quorum.storage.models import AccessContext, EventQuery
    storage, run, engine, _ = recording
    original, provider = storage.record_model_call, engine.models.adapter.complete
    calls, lost = [], set()
    def complete(*args):
        calls.append(1)
        return provider(*args)
    def record(call, *, key):
        receipt = original(call, key=key)
        if key not in lost:
            lost.add(key)
            raise OSError("lost reply")
        return receipt
    monkeypatch.setattr(engine.models.adapter, "complete", complete)
    monkeypatch.setattr(storage, "record_model_call", record)
    assert engine.run().status == "completed"
    assert len(calls) == 3
    with create_backend(storage.config, AccessContext(role="public")) as public:
        assert public.read_events(EventQuery(run_id=run.id)).items == []
