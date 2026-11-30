from pathlib import Path
from uuid import uuid4

import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

from db.migrate import database_migrations, load_catalog, settings
from quorum.storage import create_backend, load_config
from quorum.storage.models import Run
from quorum.storage.references import LITERAL, REF
from quorum.storage.sql_table import SQLTable
from tests.storage_contract import artifact, commit, seed
from tests.test_record_references import record


def test_bulk_delete_count_and_selection_follow_local_changes(remote_backend):
    with remote_backend._connect() as conn:
        conn.execute("CREATE TEMP TABLE deletion_probe (id uuid PRIMARY KEY, data jsonb)")
        first, second = str(uuid4()), str(uuid4())
        conn.execute("INSERT INTO deletion_probe VALUES (%s,%s)", (first, Jsonb({"id": first})))
        table = SQLTable(conn, "deletion_probe")
        table.remove_ids([first])  # No full row was read.
        assert len(table) == 0 and table.select({}, {}, ("id",)) == []
        table[second] = {"id": second}
        assert len(table) == 1 and table.select({}, {}, ("id",)) == [{"id": second}]
        table.flush_deletes()
        table.flush()
        assert len(table) == 1
        table.remove_ids([second])
        assert len(table) == 0
        table.flush_deletes()
        assert len(table) == 0


def test_batch_object_errors_retry_without_deleting_prefix_siblings(remote_backend, monkeypatch):
    store = remote_backend
    _, _, run = seed(store)
    spec = artifact(store, run)
    with store._transaction() as state:
        blob = dict(state["blobs"][state["artifacts"][spec.id]["blob_id"]])
    key, bucket = store._key(blob), store.config.postgres_minio.minio.bucket
    store._client.put_object(Bucket=bucket, Key=key + "-sibling", Body=b"keep")
    original = store._client.delete_objects
    monkeypatch.setattr(store._client, "delete_objects", lambda **kwargs: {"Errors": [{"Code": "AccessDenied"}]})
    receipt = store.delete_run(run.id, key="delete")
    store.process_pending_operations()
    assert store.deletion_progress(receipt.operation_id)[0]["retrying_objects"] == 1
    monkeypatch.setattr(store._client, "delete_objects", original)
    with store._transaction(write=True) as state:
        for job in state["object_jobs"].values():
            job["next_attempt_at"] = 0
    store.process_pending_operations()
    assert store.get_operation("delete").state == "succeeded"
    result = store._client.get_object(Bucket=bucket, Key=key + "-sibling")
    try:
        assert result["Body"].read() == b"keep"
    finally:
        result["Body"].close()


def test_upgrade_backfills_nested_shared_records_and_literal_escapes(request):
    path = request.config.getoption("--remote-config")
    if not path:
        pytest.skip("Requires disposable PostgreSQL/MinIO")
    config = load_config(path)
    schema = "quorum_upgrade_" + uuid4().hex
    config.postgres_minio.postgres.schema_name = schema
    migration = settings(Path(path))
    migration["postgres_minio"]["postgres"]["schema"] = schema
    catalog = load_catalog(Path("db/migrations"))
    database_migrations(migration, [m for m in catalog if m.id < "0004"], apply=True)
    with create_backend(config) as store:
        try:
            experiment, episode, first = seed(store)
            second = Run(experiment_id=experiment.id, episode_id=episode.id)
            store.create_run(second, key="second")
            payload = record()
            payload["fields"]["child"] = record("nested" * 100)
            payload["fields"]["literal"] = {REF: "not-a-reference"}
            payload["fields"]["escaped"] = {LITERAL: {REF: record("deep" * 100)}}
            for run in (first, second):
                commit(store, run, key=run.id, record_json={"shared": payload})
            database_migrations(migration, catalog, apply=True)
            with store._transaction() as state:
                assert len(state["record_payloads"]) == 3
                assert state["record_payloads"].conn.execute("SELECT count(*) FROM record_payload_links").fetchone()[0] == 4
            store.delete_run(first.id, key="delete-first")
            assert store.read_commits(second.id)[0]["record_json"] == {"shared": payload}
            with store._transaction() as state:
                assert len(state["record_payloads"]) == 3
            store.delete_run(second.id, key="delete-second")
            store.process_pending_operations()
            with store._transaction() as state:
                assert len(state["record_payloads"]) == 0
                assert state["record_payloads"].conn.execute("SELECT count(*) FROM record_payload_links").fetchone()[0] == 0
        finally:
            with store._connect() as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
