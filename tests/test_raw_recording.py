from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.runner import build_engine
from quorum.services.engine_recording import BackendRecorder
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict, IntegrityError, Unavailable
from quorum.storage.raw import RawRunWriter, apply_record, records
from tests.storage_contract import seed


def test_raw_engine_writes_only_append_stream_and_ingests_identical_commits(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        path = tmp_path / "run.jsonl"
        writer = RawRunWriter(path.open("xb"), store.get_run(run.id), 10000000)
        engine = build_engine(load_config(Path("configs/toy.yaml")))
        with monkeypatch.context() as patch:
            patch.setattr(store, "_load", lambda: pytest.fail("query store accessed during recording"))
            recorder = BackendRecorder(writer, run.id, engine)
            assert engine.run().status == "completed"
            writer.close()
        with path.open("rb") as stream:
            frames = list(records(stream))
        assert frames[0]["type"] == "header" and frames[-1]["type"] == "seal"
        for frame in frames[1:-1]:
            apply_record(store, frame)
        assert store.get_run(run.id)["last_commit_hash"] == recorder.previous_hash
        assert len(store.read_model_calls(run.id)) == 3
        # Ingestion can be retried without duplicating records.
        for frame in frames[1:-1]:
            apply_record(store, frame)
        assert len(store.read_commits(run.id)) == recorder.sequence


def test_torn_tail_preserves_prefix_but_corrupt_complete_frame_is_rejected(tmp_path):
    path = tmp_path / "raw"
    from quorum.storage.models import Run
    run = Run(experiment_id="a", episode_id="b").model_dump(mode="json")
    writer = RawRunWriter(path.open("xb"), run, 10000)
    writer.close()
    content = path.read_bytes()
    path.write_bytes(content.splitlines(keepends=True)[0] + b'{"partial":')
    with path.open("rb") as stream:
        assert len(list(records(stream))) == 1
    path.write_bytes(content + b'{"partial":')
    with path.open("rb") as stream, pytest.raises(IntegrityError):
        list(records(stream))
    path.write_bytes(content.replace(b'"format":1', b'"format":2'))
    with path.open("rb") as stream, pytest.raises(IntegrityError):
        list(records(stream))


def test_raw_frames_retain_exact_canonical_encoding(tmp_path):
    import json

    from quorum.storage.models import Run, canonical
    path = tmp_path / "canonical.jsonl"
    writer = RawRunWriter(path.open("xb"), Run(experiment_id="a", episode_id="b").model_dump(mode="json"), 10000)
    writer._append({"type": "test", "unicode": "雪\n\"", "float": -0.0})
    writer.close()
    for line in path.read_bytes().splitlines(keepends=True):
        assert canonical(json.loads(line)) + b"\n" == line


def test_failed_flush_poison_writer_and_does_not_acknowledge_commit(tmp_path, monkeypatch):
    from quorum.storage.models import CommitBatch, Run
    run = Run(experiment_id="a", episode_id="b").model_dump(mode="json")
    writer = RawRunWriter((tmp_path / "raw").open("xb"), run, 10000)
    batch = CommitBatch(run_id=run["id"], seq=1, expected_revision=1, sim_time_us=0, state_hash="a")
    monkeypatch.setattr("quorum.storage.raw.os.fsync", lambda _: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        writer.commit_transition(batch, key="first")
    assert writer.run["last_commit_seq"] == 0
    with pytest.raises(Unavailable):
        writer.commit_transition(batch, key="first")
    writer.close()


def test_raw_idempotency_and_foreign_boundary(tmp_path):
    from quorum.storage.models import CommitBatch, Run
    run = Run(experiment_id="a", episode_id="b").model_dump(mode="json")
    writer = RawRunWriter((tmp_path / "raw").open("xb"), run, 10000)
    try:
        batch = CommitBatch(run_id=run["id"], seq=1, expected_revision=1, sim_time_us=0, state_hash="a")
        first = writer.commit_transition(batch, key="first")
        assert writer.commit_transition(batch, key="first") == first
        with pytest.raises(Conflict):
            writer.commit_transition(batch.model_copy(update={"state_hash": "b"}), key="first")
        with pytest.raises(Conflict):
            writer.commit_transition(batch, key="second")
    finally:
        writer.close()


def test_session_defers_queries_and_preserves_raw_as_managed_artifact(tmp_path, monkeypatch):
    from quorum.storage.models import Owner
    config = StorageConfig(file={"root": tmp_path})
    with create_backend(config) as store, create_backend(config) as reader:
        _, _, run = seed(store)
        with store.recording_session(run.id) as writer:
            engine = build_engine(load_config(Path("configs/toy.yaml")))
            with monkeypatch.context() as patch:
                patch.setattr(store, "_load", lambda: pytest.fail("catalog read on hot path"))
                recorder = BackendRecorder(writer, run.id, engine)
                assert engine.run().status == "completed"
            assert reader.read_commits(run.id) == []
            assert reader.get_run(run.id)["status"] == "queued"
            import portalocker
            with pytest.raises(portalocker.exceptions.LockException):
                with reader.recording_session(run.id):
                    pytest.fail("second writer admitted")
            with pytest.raises(Conflict, match="pending raw"):
                reader.delete(reader.plan_delete(run_id=run.id), key="too-early")
        assert reader.get_run(run.id)["last_commit_hash"] == recorder.previous_hash
        assert not store.has_pending_recording(run.id)
        raw = next(a for a in store.list_artifacts(Owner(kind="run", id=run.id))
                   if a.logical_name == "recording.raw.jsonl")
        import io
        assert list(records(io.BytesIO(store.read_artifact(raw.id))))[-1] == {"type": "seal"}
        assert store.ingest_recording(run.id)["already_ingested"]
        store.delete_run(run.id, key="delete")
        store.process_pending_operations()
        assert not list((tmp_path / "blobs").glob("*/*"))


def test_ingestion_failure_publishes_nothing_and_retry_reuses_raw(tmp_path, monkeypatch):
    config = StorageConfig(file={"root": tmp_path})
    with create_backend(config) as store:
        _, _, run = seed(store)
        original = store._atomic
        def fail(path, content):
            if path.suffix == ".txn":
                raise OSError("query publication failed")
            return original(path, content)
        with monkeypatch.context() as patch:
            with pytest.raises(OSError, match="publication"):
                with store.recording_session(run.id) as writer:
                    engine = build_engine(load_config(Path("configs/toy.yaml")))
                    BackendRecorder(writer, run.id, engine)
                    assert engine.run().status == "completed"
                    patch.setattr(store, "_atomic", fail)
        assert store.has_pending_recording(run.id)
        assert store.read_commits(run.id) == []
        assert store.list_artifacts({"kind": "run", "id": run.id}) == []
        store.ingest_recording(run.id, recover=True)
        assert store.get_run(run.id)["status"] == "incomplete"
        assert len(store.read_commits(run.id)) == len(engine.commits) + 1


def test_interrupted_session_requires_recovery_and_cannot_be_overwritten(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path})) as store:
        _, _, run = seed(store)
        with pytest.raises(RuntimeError):
            with store.recording_session(run.id) as writer:
                engine = build_engine(load_config(Path("configs/toy.yaml")))
                BackendRecorder(writer, run.id, engine)
                raise RuntimeError("interrupted")
        assert store.has_pending_recording(run.id)
        with pytest.raises(Conflict):
            with store.recording_session(run.id):
                pass
        store.ingest_recording(run.id, recover=True)
        assert store.get_run(run.id)["last_commit_seq"] == 1
        assert store.get_run(run.id)["status"] == "incomplete"


def test_process_crash_recovers_only_complete_frames(tmp_path):
    import subprocess
    import sys

    config = StorageConfig(file={"root": tmp_path})
    with create_backend(config) as store:
        _, _, run = seed(store)
        script = """
import os, sys
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import CommitBatch
with create_backend(StorageConfig(file={'root':sys.argv[1]})) as store:
    with store.recording_session(sys.argv[2]) as writer:
        writer.commit_transition(CommitBatch(run_id=sys.argv[2], seq=1,
            expected_revision=1, sim_time_us=0, state_hash='prefix'), key='prefix')
        writer.stream.write(b'{"torn":')
        writer.stream.flush()
        os._exit(0)
"""
        subprocess.run([sys.executable, "-c", script, str(tmp_path), run.id], check=True, timeout=30)
        with pytest.raises(IntegrityError, match="Unsealed"):
            store.ingest_recording(run.id)
        assert store.read_commits(run.id) == []
        assert store.ingest_recording(run.id, recover=True)["recovered"]
        assert store.get_run(run.id)["last_commit_seq"] == 1
        assert store.get_run(run.id)["status"] == "incomplete"


def test_independent_runs_can_record_concurrently_without_catalog_updates(tmp_path):
    from quorum.storage.models import CommitBatch, Run
    config = StorageConfig(file={"root": tmp_path})
    with create_backend(config) as first, create_backend(config) as second:
        exp, episode, one = seed(first)
        two = Run(experiment_id=exp.id, episode_id=episode.id)
        first.create_run(two, key=two.id)
        with first.recording_session(one.id) as a:
            with second.recording_session(two.id) as b:
                for writer, run in [(a, one), (b, two)]:
                    writer.commit_transition(CommitBatch(run_id=run.id, seq=1, expected_revision=1,
                        sim_time_us=0, state_hash='recorded'), key=run.id + ':first')
                assert first.read_commits(one.id) == second.read_commits(two.id) == []
            assert second.get_run(two.id)["last_commit_seq"] == 1
        assert first.get_run(one.id)["last_commit_seq"] == 1


def test_raw_stream_is_bounded_and_verified(tmp_path):
    import io

    from quorum.storage.ingest import IngestProjection
    from quorum.storage.models import ArtifactSpec, Owner
    class BoundedStream(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 1024 * 1024
            return super().read(size)
    content = b"{raw log}\n" * 200000
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="raw", kind="raw_recording")
        with store._transaction(write=True) as state:
            projection = IngestProjection(store, state, run.id)
            projection.put_raw_stream(spec, BoundedStream(content), key="stream")
        assert store.read_artifact(spec.id) == content
        assert store.get_operation("stream").state == "succeeded"
