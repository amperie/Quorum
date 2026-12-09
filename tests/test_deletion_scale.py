"""Large catalogs exercise the real SQL deletion trigger without uploading blobs."""
from copy import deepcopy
from uuid import uuid4

from psycopg.types.json import Jsonb

from quorum.storage.sql_table import SQLTable
from tests.storage_contract import artifact, seed


def test_large_record_graph_deletes_in_bounded_batches_and_keeps_shared_values(remote_backend, monkeypatch):
    from time import monotonic

    from quorum.storage.models import Run
    from quorum.storage.references import REF, RecordPool
    from tests.storage_contract import commit
    from tests.test_record_references import record

    store = remote_backend
    experiment, episode, removed = seed(store)
    kept = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_run(kept, key=kept.id)
    shared = record('shared value' * 100)
    for run in (removed, kept):
        commit(store, run, key='commit-' + run.id, record_json={'shared': shared})
    pool = RecordPool()
    roots = [pool.encode({'type': 'scale', 'version': 1,
        'fields': {'index': index, 'shared': shared, 'padding': 'x' * 300}})[REF] for index in range(10000)]
    with store._transaction(write=True) as state:
        conn = state['events'].conn
        template = dict(conn.execute('SELECT data FROM events WHERE run_id=%s', (removed.id,)).fetchone()[0])
        existing = {str(row[0]) for row in conn.execute('SELECT id FROM record_payloads')}
        with conn.cursor() as cursor:
            with cursor.copy('COPY record_payloads (id,data) FROM STDIN') as copy:
                for identity, node in pool.nodes.items():
                    if identity not in existing:
                        copy.write_row((identity, Jsonb(node)))
            with cursor.copy('COPY events (id,data) FROM STDIN') as copy:
                for index in range(50000):
                    identity = str(uuid4())
                    row = {**template, 'id': identity, 'seq': index + 2, 'record_encoding': 1,
                           'payload_json': {REF: roots[index % len(roots)]}}
                    copy.write_row((identity, Jsonb(row)))
    statements = []
    original = SQLTable.flush_deletes
    def bounded(table):
        # Observe real SQL batch sizes, including the early root flush and final flush.
        class Connection:
            def execute(self, statement, params):
                statements.append(len(params[0]))
                return connection.execute(statement, params)
        connection = table.conn
        table.conn = Connection()
        try:
            return original(table)
        finally:
            table.conn = connection
    monkeypatch.setattr(SQLTable, 'flush_deletes', bounded)
    started = monotonic()
    store.delete_run(removed.id, key='large-record-delete')
    print(f'50,000-event deletion: {monotonic() - started:.2f}s')
    assert statements and max(statements) <= 1000
    assert store.read_commits(kept.id)[0]['record_json'] == {'shared': shared}
    with store._transaction() as state:
        assert len(state['record_payloads']) == 1
        assert state['record_payloads'].conn.execute('SELECT count(*) FROM record_payload_links').fetchone()[0] == 1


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
    artifact_reads = []
    read = SQLTable.__getitem__
    def counted(table, key):
        if table.name.as_string() == '"artifacts"':
            artifact_reads.append(key)
        return read(table, key)
    monkeypatch.setattr(SQLTable, '__getitem__', counted)
    receipt = store.delete(plan, key='bulk-scale')
    assert not artifact_reads  # Validation and blob lookup must both stay batched.
    assert receipt.state == 'pending'
    assert len([criteria for table, criteria in calls if table == '"artifacts"' and 'blob_id' in criteria]) == 1
    assert store.deletion_progress(receipt.operation_id)[0]['total_objects'] == count + 1
    with store._transaction() as state:
        conn = state['blobs'].conn
        conn.execute('SET LOCAL enable_seqscan=off')
        explanation = conn.execute("EXPLAIN SELECT 1 FROM object_jobs WHERE blob_id=%s AND state <> 'succeeded'", (blob['id'],)).fetchall()
        assert 'object_jobs_pending_blob' in str(explanation)
