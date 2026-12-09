from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest

from quorum.core.config import load_config
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.storage import create_backend
from quorum.storage.models import Run
from tests.storage_contract import commit, seed
from tests.test_record_references import record


def queued(store):
    with store._query() as conn:
        return conn.execute("SELECT count(*) FROM record_gc_candidates").fetchone()[0]


def test_new_run_finishes_and_replays_while_deletion_reclaims_records(remote_backend, monkeypatch):
    store = remote_backend
    _, _, old = seed(store)
    commit(store, old, record_json=record())
    entered, release = Event(), Event()
    collect = store._collect_record_batch

    def pause_between_transactions():
        result = collect()
        entered.set()
        assert release.wait(30)
        return result

    monkeypatch.setattr(store, "_collect_record_batch", pause_between_transactions)
    with ThreadPoolExecutor(max_workers=2) as pool:
        deleting = pool.submit(store.delete_run, old.id, key="old-delete")
        try:
            assert entered.wait(10)
            with create_backend(store.config) as other:
                run = pool.submit(EngineRuns(other).execute, load_config(Path("configs/toy.yaml"))).result(timeout=20)
                assert run["status"] == "completed" and not deleting.done()
                assert EngineReplay(other).replay(run["run_id"])["replay_verified"]
        finally:
            release.set()
        assert deleting.result(timeout=10).state == "pending"


def test_gc_defers_to_active_writer_and_resumes_after_restart(remote_backend, monkeypatch):
    store = remote_backend
    _, _, old = seed(store)
    commit(store, old, record_json=record())
    with monkeypatch.context() as patch:
        patch.setattr(store, "_collect_records", lambda: None)
        store.delete_run(old.id, key="delete")
    assert queued(store)
    with create_backend(store.config) as restarted, store._transaction(write=True):
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(restarted._collect_record_batch).result(timeout=2) is False
        assert queued(restarted)
    with create_backend(store.config) as restarted:
        restarted.process_pending_operations()
        assert queued(restarted) == 0
        with restarted._query() as conn:
            assert conn.execute("SELECT count(*) FROM record_payloads").fetchone()[0] == 0


def test_new_reference_after_deletion_keeps_shared_payload(remote_backend, monkeypatch):
    store = remote_backend
    experiment, episode, old = seed(store)
    payload = record()
    commit(store, old, record_json=payload)
    with monkeypatch.context() as patch:
        patch.setattr(store, "_collect_records", lambda: None)
        store.delete_run(old.id, key="delete")
    kept = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_run(kept, key="kept")
    commit(store, kept, key="new-reference", record_json=payload)
    store._collect_records()
    assert queued(store) == 0
    assert store.read_commits(kept.id)[0]["record_json"] == payload
    store.delete_run(kept.id, key="last-reference")
    with store._query() as conn:
        assert conn.execute("SELECT count(*) FROM record_payloads").fetchone()[0] == 0


def test_failed_gc_batch_rolls_back_queue_and_retries(remote_backend, monkeypatch):
    import psycopg
    store = remote_backend
    _, _, old = seed(store)
    commit(store, old, record_json=record())
    with monkeypatch.context() as patch:
        patch.setattr(store, "_collect_records", lambda: None)
        store.delete_run(old.id, key="delete")
    count = queued(store)
    assert count
    with store._connect() as conn:
        # This fixture-only trigger fails after queue entries have been removed.
        from psycopg import sql
        schema = store.config.postgres_minio.postgres.schema_name
        conn.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
        conn.execute("""CREATE FUNCTION fail_gc() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'test failure'; END; $$;
            CREATE TRIGGER fail_gc BEFORE DELETE ON record_payloads
                FOR EACH STATEMENT EXECUTE FUNCTION fail_gc()""")
        try:
            with pytest.raises(psycopg.Error, match="test failure"):
                store._collect_record_batch()
            assert queued(store) == count
        finally:
            conn.execute("DROP TRIGGER fail_gc ON record_payloads")
    store._collect_records()
    assert queued(store) == 0


def test_collection_is_bounded_and_maintenance_drains_leftover_queue(remote_backend):
    store = remote_backend
    _, _, kept = seed(store)
    payload = record()
    commit(store, kept, record_json=payload)
    with store._transaction(write=True) as state:
        state["record_payloads"].conn.execute(
            "INSERT INTO record_gc_candidates SELECT unnest(%s::uuid[])",
            ([str(uuid4()) for _ in range(600)],))
    store._collect_records(max_batches=1)
    assert queued(store) == 600 - 256
    # No pending deletion operation is required to resume durable record cleanup.
    store.process_pending_operations()
    assert queued(store) == 0
    assert store.read_commits(kept.id)[0]["record_json"] == payload
