"""Large catalogs exercise the real SQL deletion trigger without uploading blobs."""
from copy import deepcopy
from uuid import uuid4

from psycopg.types.json import Jsonb

from quorum.storage.sql_table import SQLTable
from tests.storage_contract import artifact, seed


def test_many_objects_are_queued_with_bounded_reference_queries(remote_backend, monkeypatch):
    store = remote_backend
    _, _, run = seed(store)
    spec = artifact(store, run)
    count = 2000
    with store._transaction(write=True) as state:
        template = deepcopy(state['artifacts'][spec.id])
        blob = deepcopy(state['blobs'][template['blob_id']])
        conn = state['blobs'].conn
        # These catalog-only objects have unique fixture-owned keys; cleanup
        # safely treats their missing bytes as already deleted.
        with conn.cursor() as cursor:
            blobs, artifacts = [], []
            for _ in range(count):
                bid, aid = str(uuid4()), str(uuid4())
                blobs.append((bid, Jsonb({**blob, 'id': bid, 'object_key': 'scale/' + bid})))
                artifacts.append((aid, Jsonb({**template, 'id': aid, 'blob_id': bid, 'logical_name': aid})))
            cursor.executemany('INSERT INTO blobs (id,data) VALUES (%s,%s)', blobs)
            cursor.executemany('INSERT INTO artifacts (id,data) VALUES (%s,%s)', artifacts)
    calls = []
    original = SQLTable.select
    def selected(table, criteria, exclude, fields=None):
        calls.append((table.name.as_string(), criteria))
        return original(table, criteria, exclude, fields)
    monkeypatch.setattr(SQLTable, 'select', selected)
    plan = store.plan_delete(run_id=run.id)
    receipt = store.delete(plan, key='bulk-scale')
    assert receipt.state == 'pending'
    assert len([criteria for table, criteria in calls if table == '"artifacts"' and 'blob_id' in criteria]) == 1
    assert store.deletion_progress(receipt.operation_id)[0]['total_objects'] == count + 1
    with store._transaction() as state:
        conn = state['blobs'].conn
        conn.execute('SET LOCAL enable_seqscan=off')
        explanation = conn.execute("EXPLAIN SELECT 1 FROM object_jobs WHERE blob_id=%s AND state <> 'succeeded'", (blob['id'],)).fetchall()
        assert 'object_jobs_pending_blob' in str(explanation)
