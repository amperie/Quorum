import pytest

from quorum.storage.errors import IntegrityError, Unavailable
from quorum.storage.models import EventQuery, RunQuery
from tests.storage_contract import artifact, commit, seed


def test_remote_recording_and_idempotency(remote_backend):
    backend = remote_backend
    _, _, run = seed(backend)
    batch, receipt = commit(backend, run)
    assert backend.commit_transition(batch, key="commit-1") == receipt
    assert backend.get_run(run.id)["last_commit_seq"] == 1
    assert len(backend.read_events(EventQuery(run_id=run.id)).items) == 1
    assert backend.list_runs(RunQuery()).items[0]["id"] == run.id


def test_remote_shared_versioned_objects_and_deletion(remote_backend):
    backend = remote_backend
    _, _, run = seed(backend)
    first = artifact(backend, run, "first")
    second = artifact(backend, run, "second")
    assert backend.get_artifact(first.id).blob_id == backend.get_artifact(second.id).blob_id
    config = backend.config.postgres_minio.minio
    with backend._transaction() as state:
        blob = next(iter(state["blobs"].values()))
        object_key = backend._key(blob)
    # Simulate ambiguous historical PUTs and a delete marker on the same managed key.
    for _ in range(2):
        backend._client.put_object(Bucket=config.bucket, Key=object_key, Body=b"hello")
    backend._client.delete_object(Bucket=config.bucket, Key=object_key)
    backend.delete_artifact(first.id, key="first-delete")
    backend.process_pending_operations()
    assert backend.read_artifact(second.id) == b"hello"
    backend.delete_run(run.id, key="run-delete")
    backend.process_pending_operations()
    assert backend.get_operation("run-delete").state == "succeeded"
    listing = backend._client.list_object_versions(Bucket=config.bucket, Prefix=config.prefix)
    assert not listing.get("Versions") and not listing.get("DeleteMarkers")


def test_remote_failed_publication_retries_without_duplicate_objects(remote_backend, monkeypatch):
    from quorum.storage.models import ArtifactSpec, Owner
    backend = remote_backend
    _, _, run = seed(backend)
    spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="retry")
    original = backend._read_blob
    monkeypatch.setattr(backend, "_read_blob", lambda blob: (_ for _ in ()).throw(Unavailable("injected")))
    with pytest.raises(Unavailable):
        backend.put_artifact(spec, b"bytes", key="upload")
    assert backend.get_operation("upload").state == "pending"
    monkeypatch.setattr(backend, "_read_blob", original)
    backend.put_artifact(spec, b"bytes", key="upload")
    assert backend.read_artifact(spec.id) == b"bytes"
    config = backend.config.postgres_minio.minio
    versions = backend._client.list_object_versions(Bucket=config.bucket, Prefix=config.prefix)
    assert len(versions["Versions"]) == 1


def test_database_trigger_preserves_cleanup_intent(remote_backend):
    backend = remote_backend
    _, _, run = seed(backend)
    spec = artifact(backend, run)
    from psycopg import sql
    with backend._connect() as conn:
        conn.execute(sql.SQL("DELETE FROM {} WHERE id=%s").format(
            sql.Identifier(backend.config.postgres_minio.postgres.schema_name, "artifacts")), (spec.id,))
    backend.process_pending_operations()
    assert backend.health()["pending_jobs"] == 0


def test_running_backend_rejects_changed_logical_schema(remote_backend):
    from psycopg import sql
    backend = remote_backend
    table = sql.Identifier(backend.config.postgres_minio.postgres.schema_name, "store_metadata")
    with backend._connect() as conn:
        conn.execute(sql.SQL("UPDATE {} SET schema_version=2").format(table))
    with pytest.raises(IntegrityError):
        backend.health()
    with pytest.raises(IntegrityError):
        backend.list_runs(RunQuery())


def test_connection_pool_reuses_sessions_and_rolls_back(remote_backend):
    store = remote_backend
    with store._connection() as conn:
        first = conn.info.backend_pid
    with pytest.raises(RuntimeError):
        with store._connection() as conn, conn.transaction():
            assert conn.info.backend_pid == first
            conn.execute("CREATE TEMP TABLE pool_failure (id int)")
            raise RuntimeError("rollback")
    with store._connection() as conn:
        assert conn.info.backend_pid == first
        assert conn.execute("SELECT to_regclass('pg_temp.pool_failure')").fetchone()[0] is None
