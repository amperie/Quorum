from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import (
    AccessDenied,
    Conflict,
    DependencyConflict,
    IntegrityError,
    InvalidQuery,
    NotFound,
)
from quorum.storage.file import FileStorageBackend
from quorum.storage.models import (
    AccessContext,
    ArtifactSpec,
    Checkpoint,
    CommitBatch,
    EventQuery,
    MetricDefinition,
    MetricResult,
    Owner,
    Run,
    RunQuery,
    digest,
)
from quorum.storage.recording import RecordingAdapter
from tests.storage_contract import artifact, commit, seed


@pytest.fixture
def backend(tmp_path):
    config = StorageConfig(file={"root": tmp_path / "store"}, maintenance={"orphan_grace_seconds": 0})
    with create_backend(config) as store:
        yield store


def test_record_reopen_compact_and_idempotency(backend):
    _, _, run = seed(backend)
    batch, receipt = commit(backend, run)
    assert backend.commit_transition(batch, key="commit-1") == receipt
    with pytest.raises(Conflict):
        backend.commit_transition(batch.model_copy(update={"state_hash": "wrong"}), key="commit-1")
    backend.compact()
    backend.close()
    backend.open()
    assert backend.get_run(run.id)["last_commit_hash"] == receipt.result["record_hash"]
    assert len(backend.read_events(EventQuery(run_id=run.id)).items) == 1
    commit(backend, run, 2)


def test_commit_failure_never_publishes_state(backend, monkeypatch):
    _, _, run = seed(backend)
    recorder = RecordingAdapter(backend, run.id, "old")
    batch = CommitBatch(run_id=run.id, seq=1, expected_revision=1, sim_time_us=1, state_hash="new")
    original = backend._atomic
    def fail(path, content):
        if path.suffix == ".txn":
            raise OSError("injected")
        return original(path, content)
    monkeypatch.setattr(backend, "_atomic", fail)
    with pytest.raises(OSError):
        recorder.commit(batch, "new", key="failure")
    assert recorder.state == "old"
    assert backend.get_run(run.id)["last_commit_seq"] == 0


@pytest.mark.parametrize("status", ["pending", "blocked", "failed"])
def test_unconfirmed_commit_never_publishes_state(backend, monkeypatch, status):
    from quorum.storage.errors import Unavailable
    from quorum.storage.models import Receipt
    _, _, run = seed(backend)
    recorder = RecordingAdapter(backend, run.id, "old")
    batch = CommitBatch(run_id=run.id, seq=1, expected_revision=1, sim_time_us=1, state_hash="new")
    monkeypatch.setattr(backend, "commit_transition", lambda *args, **kwargs: Receipt(operation_id="op", state=status))
    with pytest.raises(Unavailable):
        recorder.commit(batch, "new", key="unconfirmed")
    assert recorder.state == "old"


def test_shared_bytes_are_deleted_only_after_last_reference(backend):
    _, _, run = seed(backend)
    one = artifact(backend, run, "one")
    two = artifact(backend, run, "two")
    assert backend.get_artifact(one.id).blob_id == backend.get_artifact(two.id).blob_id
    plan = backend.plan_delete(artifact_id=one.id)
    backend.delete(plan, key="delete-one")
    backend.process_pending_operations()
    assert backend.read_artifact(two.id) == b"hello"
    backend.delete(backend.plan_delete(run_id=run.id), key="delete-run")
    backend.process_pending_operations()
    assert backend.get_operation("delete-run").state == "succeeded"
    with pytest.raises(NotFound):
        backend.get_run(run.id)
    assert not list((backend.root / "blobs").glob("*/*"))


def test_dependency_and_stale_plan_checks(backend):
    _, _, run = seed(backend)
    source = artifact(backend, run, "source")
    artifact(backend, run, "dependent", dependencies=[source.id])
    with pytest.raises(DependencyConflict):
        backend.delete(backend.plan_delete(artifact_id=source.id), key="blocked")
    plan = backend.plan_delete(run_id=run.id)
    backend.update_run_metadata(run.id, {"user": {"notes": "x"}}, expected_revision=1, key="notes")
    with pytest.raises(Conflict):
        backend.delete(plan, key="stale")


def test_paging_filters_and_event_high_water(backend):
    experiment, episode, run = seed(backend)
    other = Run(experiment_id=experiment.id, episode_id=episode.id, name="second")
    backend.create_run(other, key="second")
    page = backend.list_runs(RunQuery(limit=1))
    assert page.next_cursor
    assert len(backend.list_runs(RunQuery(limit=1, cursor=page.next_cursor)).items) == 1
    commit(backend, run)
    with pytest.raises(Conflict):
        backend.list_runs(RunQuery(limit=1, cursor=page.next_cursor))
    assert len(backend.list_runs(RunQuery(filters={"scenario": "toy", "campaign_kind": "clean"})).items) == 2
    with pytest.raises(InvalidQuery):
        backend.list_runs(RunQuery(filters={"invented": "x"}))
    high = backend.read_events(EventQuery(run_id=run.id)).high_water
    commit(backend, run, 2)
    assert len(backend.read_events(EventQuery(run_id=run.id, through_seq=high)).items) == 1


def test_authorization_and_integrity(backend):
    _, _, run = seed(backend)
    private = artifact(backend, run, access_class="agent-private", subject_id="alice")
    with FileStorageBackend(backend.config, AccessContext(role="agent", subject_id="bob")) as reader:
        with pytest.raises(AccessDenied):
            reader.read_artifact(private.id)
        with pytest.raises(AccessDenied):
            reader.get_run(run.id)
    with FileStorageBackend(backend.config, AccessContext(role="agent", subject_id="alice")) as reader:
        assert reader.read_artifact(private.id) == b"hello"
    # Resolve the actual private artifact’s indexed object, not a retired blob layout.
    blob_id = backend.get_artifact(private.id).blob_id
    with backend._transaction() as state:
        path = backend._blob_path(state["blobs"][blob_id])
    path.write_bytes(b"bad")
    with pytest.raises(IntegrityError):
        backend.read_artifact(private.id)
    assert backend.reconcile()["integrity_errors"]


def test_concurrent_idempotent_creation(backend):
    _, _, run = seed(backend)
    def write():
        with FileStorageBackend(backend.config) as other:
            return other.update_run_metadata(run.id, {"user": {"notes": "same"}}, expected_revision=1, key="same")
    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = list(pool.map(lambda _: write(), range(3)))
    assert len({r.operation_id for r in receipts}) == 1
    assert backend.get_run(run.id)["revision"] == 2


def test_checkpoint_branch_and_metric_finalization(backend):
    experiment, episode, run = seed(backend, capabilities_json={"checkpoint": True})
    commit(backend, run)
    snapshot = artifact(backend, run, "snapshot", content=b'{"schema_version":1,"artifacts":[]}', kind="checkpoint_manifest")
    ck = Checkpoint(run_id=run.id, commit_seq=1, sim_time_us=1, state_hash="state-1",
                    manifest_artifact_id=snapshot.id, capabilities_json={"fork": True})
    backend.register_checkpoint(ck, key="checkpoint")
    child = Run(experiment_id=experiment.id, episode_id=episode.id)
    backend.create_child_run(child, ck.id, {"seed": "2"}, key="child")
    assert backend.get_lineage(child.id)[0]["parent_run_id"] == run.id
    assert backend.plan_delete(run_id=run.id).blockers
    metric = MetricDefinition(namespace="toy", name="score", version="1", code_hash="x", units="points")
    backend.register_metric_definition(metric, key="definition")
    result = MetricResult(run_id=run.id, definition_id=metric.id, metric_key="score", source_commit_seq=1, value_json=3)
    backend.finalize_run(run.id, "completed", expected_revision=2, metrics=[result], key="finish")
    assert backend.read_metrics(run.id)[0]["value_json"] == 3
    backend.delete(backend.plan_delete(run_id=run.id, subtree=True), key="tree")
    backend.process_pending_operations()
    assert backend.get_operation("tree").state == "succeeded"


def test_journal_damage_is_not_silently_accepted(backend):
    seed(backend)
    last = sorted((backend.root / "journal").glob("*.txn"))[-1]
    last.write_bytes(last.read_bytes()[:-5])
    with pytest.raises(IntegrityError):
        backend.health()


def test_incomplete_temporary_file_is_not_a_commit(backend):
    seed(backend)
    before = backend.health()
    (backend.root / "journal" / "aborted.tmp").write_bytes(b"torn")
    assert backend.health() == before


def test_file_schema_upgrade_preserves_identity(backend):
    _, _, run = seed(backend)
    backend.compact()
    with backend._locked():
        state, last_hash = backend._load()
        store_id = state["meta"]["store_id"]
        state["meta"]["schema_version"] = 0
        del state["runs"][run.id]["metadata_json"]
        backend._save_snapshot(state, last_hash)
    with pytest.raises(IntegrityError):
        backend.update_run_metadata(run.id, {}, expected_revision=1, key="before-upgrade")
    assert backend.migrate_schema() == {"schema_version": 1}
    assert backend.migrate_schema() == {"schema_version": 1}
    assert backend.health()["store_id"] == store_id
    assert backend.get_run(run.id)["metadata_json"] == {}


def test_forged_plan_cannot_drop_dependency_checks(backend):
    _, _, run = seed(backend)
    source = artifact(backend, run, "source")
    artifact(backend, run, "dependent", dependencies=[source.id])
    plan = backend.plan_delete(artifact_id=source.id).model_dump()
    plan["blockers"] = []
    plan["fingerprint"] = digest({k: v for k, v in plan.items() if k != "fingerprint"})
    with pytest.raises(DependencyConflict):
        backend.delete(plan, key="forged")


def test_upload_and_delete_failures_remain_retryable(backend, monkeypatch):
    _, _, run = seed(backend)
    spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="retry")
    write = backend._write_blob
    monkeypatch.setattr(backend, "_write_blob", lambda *args: (_ for _ in ()).throw(OSError("failed upload")))
    with pytest.raises(OSError):
        backend.put_artifact(spec, b"bytes", key="upload")
    assert backend.get_operation("upload").state == "pending"
    monkeypatch.setattr(backend, "_write_blob", write)
    backend.put_artifact(spec, b"bytes", key="upload")
    assert backend.read_artifact(spec.id) == b"bytes"
    backend.delete_run(run.id, key="delete")
    remove = backend._delete_blob
    monkeypatch.setattr(backend, "_delete_blob", lambda *args: (_ for _ in ()).throw(OSError("open file")))
    backend.process_pending_operations()
    assert backend.get_operation("delete").state == "pending"
    monkeypatch.setattr(backend, "_delete_blob", remove)
    with backend._transaction(write=True) as state:
        for job in state["object_jobs"].values():
            job["next_attempt_at"] = 0
    backend.process_pending_operations()
    assert backend.delete_run(run.id, key="delete").state == "succeeded"


def test_snapshot_published_before_compaction_cleanup_is_recoverable(backend, monkeypatch):
    _, _, run = seed(backend)
    commit(backend, run)
    original = Path.unlink
    def fail(path, *args, **kwargs):
        if path.suffix == ".txn":
            raise OSError("interrupted cleanup")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", fail)
    with pytest.raises(OSError):
        backend.compact()
    assert backend.get_run(run.id)["last_commit_seq"] == 1
    commit(backend, run, 2)


def test_separate_processes_serialize_the_same_request(backend):
    import subprocess
    import sys
    _, _, run = seed(backend)
    script = """
import sys
from quorum.storage import create_backend, StorageConfig
with create_backend(StorageConfig(file={'root':sys.argv[1]})) as store:
    store.update_run_metadata(sys.argv[2], {'user':{'notes':'processes'}}, expected_revision=1, key='process-update')
"""
    processes = [subprocess.Popen([sys.executable, "-c", script, str(backend.config.file.root), run.id],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(3)]
    try:
        for process in processes:
            _, error = process.communicate(timeout=30)
            assert process.returncode == 0, error.decode()
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()
    assert backend.get_run(run.id)["revision"] == 2
