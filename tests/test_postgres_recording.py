from contextlib import contextmanager
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.runner import build_engine
from quorum.services.engine_recording import BackendRecorder
from quorum.storage import create_backend
from quorum.storage.errors import Conflict, Unavailable
from quorum.storage.models import Owner
from tests.storage_contract import seed


def test_remote_recording_has_no_database_or_object_calls_during_execution(remote_backend, monkeypatch):
    store = remote_backend
    _, _, run = seed(store)
    with store.recording_session(run.id) as writer:
        with monkeypatch.context() as patch:
            patch.setattr(store, "_connect", lambda: pytest.fail("database accessed during simulation"))
            patch.setattr(store, "_client", None)
            engine = build_engine(load_config(Path("configs/toy.yaml")))
            recorder = BackendRecorder(writer, run.id, engine)
            assert engine.run().status == "completed"
    assert store.get_run(run.id)["last_commit_hash"] == recorder.previous_hash
    assert not store.get_run(run.id)["recording_pending"]
    assert any(a.logical_name == "recording.raw.jsonl" for a in store.list_artifacts(Owner(kind="run", id=run.id)))


def test_remote_second_host_cannot_claim_pending_run(remote_backend, tmp_path):
    store = remote_backend
    _, _, run = seed(store)
    config = store.config.model_copy(deep=True)
    config.recording.root = tmp_path / "other-host"
    with create_backend(config) as other:
        with store.recording_session(run.id):
            with pytest.raises(Conflict, match="pending"):
                with other.recording_session(run.id):
                    pytest.fail("second host admitted")
            with pytest.raises(Conflict, match="pending raw"):
                other.delete_run(run.id, key="too-early")


def test_remote_failed_ingestion_retains_raw_and_publishes_no_partial_rows(remote_backend, monkeypatch):
    store = remote_backend
    _, _, run = seed(store)
    with monkeypatch.context() as patch:
        with pytest.raises(Unavailable):
            with store.recording_session(run.id) as writer:
                engine = build_engine(load_config(Path("configs/toy.yaml")))
                BackendRecorder(writer, run.id, engine)
                engine.run()
                patch.setattr(store, "_publish_recording_blob", lambda *a: (_ for _ in ()).throw(Unavailable("object outage")))
    assert store.has_pending_recording(run.id)
    assert store.read_commits(run.id) == []
    store.ingest_recording(run.id, recover=True)
    assert store.get_run(run.id)["status"] == "incomplete"
    assert len(store.read_commits(run.id)) == len(engine.commits) + 1


def test_remote_single_run_read_does_not_scan_unrelated_tables(remote_backend, monkeypatch):
    store = remote_backend
    _, _, run = seed(store)
    connect = store._connect
    statements = []
    class Connection:
        def __init__(self, conn):
            self.conn = conn
        def __getattr__(self, name):
            return getattr(self.conn, name)
        def execute(self, statement, *args, **kwargs):
            statements.append(statement.as_string(self.conn) if hasattr(statement, "as_string") else statement)
            return self.conn.execute(statement, *args, **kwargs)
    @contextmanager
    def traced():
        with connect() as conn:
            yield Connection(conn)
    monkeypatch.setattr(store, "_connect", traced)
    assert store.get_run(run.id)["id"] == run.id
    data_reads = [sql for sql in statements if "SELECT data FROM" in sql]
    assert len(data_reads) == 1 and '"runs" WHERE id=' in data_reads[0]
    assert not any("SELECT id,data FROM" in sql or "SELECT id, data FROM" in sql for sql in statements)
