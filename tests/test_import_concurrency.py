import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from zipfile import ZipFile

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict
from quorum.storage.models import Episode, Experiment, Run, RunQuery
from quorum.storage.sql_table import SQLTable
from tests.storage_contract import artifact, commit
from tests.test_record_references import record


def bundles(tmp_path, count=2):
    experiment = Experiment(name="concurrent", scenario="toy")
    episode = Episode(experiment_id=experiment.id, episode_key="episode", seed="1")
    result = []
    for index in range(count):
        with create_backend(StorageConfig(file={"root": tmp_path / str(index)})) as source:
            source.create_experiment(experiment, key="experiment")
            source.create_episode(episode, key="episode")
            run = Run(experiment_id=experiment.id, episode_id=episode.id)
            source.create_run(run, key="run")
            spec = artifact(source, run, content=f"content-{index}".encode())
            commit(source, run, record_json=record(str(index) * 1000), artifact_ids=[spec.id])
            source.finalize_run(run.id, "incomplete", expected_revision=source.get_run(run.id)["revision"], key="close")
            path = tmp_path / f"{index}.zip"
            source.export_bundle(path)
            result.append((path, run, spec))
    return experiment, episode, result


def test_independent_import_finishes_while_other_publication_is_open(remote_backend, tmp_path, monkeypatch):
    store = remote_backend
    experiment, episode, incoming = bundles(tmp_path)
    store.create_experiment(experiment, key="experiment")
    store.create_episode(episode, key="episode")
    entered, release = Event(), Event()
    publish = store._import_records

    def paused(state, tables):
        publish(state, tables)
        if incoming[0][1].id in tables["runs"]:
            entered.set()
            assert release.wait(20)

    monkeypatch.setattr(store, "_import_records", paused)
    monkeypatch.setattr(SQLTable, "items", lambda *args: pytest.fail("Import scanned an entire table"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(store.import_bundle, incoming[0][0], key="first")
        try:
            assert entered.wait(10)
            second = pool.submit(store.import_bundle, incoming[1][0], key="second")
            assert second.result(timeout=10).state == "succeeded"
            assert not first.done()
            assert [r["id"] for r in store.list_runs(RunQuery()).items] == [incoming[1][1].id]
        finally:
            release.set()
        assert first.result(timeout=10).state == "succeeded"
    for _, run, spec in incoming:
        assert store.get_run(run.id)["last_commit_seq"] == 1
        assert store.read_artifact(spec.id).startswith(b"content-")


def test_ten_imports_share_parents_and_retry_idempotently(remote_backend, tmp_path):
    _, _, incoming = bundles(tmp_path, 10)
    def ingest(item):
        path, run, _ = item
        with create_backend(remote_backend.config) as store:
            return store.import_bundle(path, key=run.id)
    with ThreadPoolExecutor(max_workers=10) as pool:
        receipts = list(pool.map(ingest, incoming))
        retries = list(pool.map(ingest, incoming))
    assert receipts == retries
    assert len(remote_backend.list_runs(RunQuery()).items) == 10
    for _, run, spec in incoming:
        assert remote_backend.read_commits(run.id)[0]["artifact_ids"] == [spec.id]
        assert remote_backend.read_artifact(spec.id).startswith(b"content-")


def test_same_import_key_serializes_retries(remote_backend, tmp_path):
    _, _, incoming = bundles(tmp_path, 1)
    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = list(pool.map(lambda _: remote_backend.import_bundle(incoming[0][0], key="same"), range(3)))
    assert len({r.operation_id for r in receipts}) == 1
    assert all(r.state == "succeeded" for r in receipts)


def test_delete_cannot_cross_uncommitted_import(remote_backend, tmp_path, monkeypatch):
    store = remote_backend
    experiment, episode, incoming = bundles(tmp_path, 1)
    store.create_experiment(experiment, key="experiment")
    store.create_episode(episode, key="episode")
    plan = store.plan_delete(experiment_id=experiment.id)
    entered, release = Event(), Event()
    publish = store._import_records
    def paused(state, tables):
        publish(state, tables)
        entered.set()
        assert release.wait(20)
    monkeypatch.setattr(store, "_import_records", paused)
    with ThreadPoolExecutor(max_workers=2) as pool:
        importing = pool.submit(store.import_bundle, incoming[0][0], key="incoming")
        try:
            assert entered.wait(10)
            deleting = pool.submit(store.delete, plan, key="delete")
            with pytest.raises(TimeoutError):
                deleting.result(timeout=.3)
        finally:
            release.set()
        importing.result(timeout=10)
        with pytest.raises(Conflict, match="expired"):
            deleting.result(timeout=10)
    assert store.get_run(incoming[0][1].id)


def test_sql_read_snapshot_does_not_block_writer(remote_backend):
    store = remote_backend
    with store._query() as reader, ThreadPoolExecutor(max_workers=1) as pool:
        before = reader.execute("SELECT revision FROM store_metadata").fetchone()[0]
        experiment = Experiment(name="during-read", scenario="toy")
        pool.submit(store.create_experiment, experiment, key="during-read").result(timeout=5)
        assert reader.execute("SELECT revision FROM store_metadata").fetchone()[0] == before
    assert store.get_experiment(experiment.id)


def test_concurrent_conflicting_parent_rolls_back_without_overwrite(remote_backend, tmp_path, monkeypatch):
    experiment, _, incoming = bundles(tmp_path)
    original = incoming[1][0]
    changed = tmp_path / "conflict.zip"
    with ZipFile(original) as reader, ZipFile(changed, "w") as writer:
        for name in reader.namelist():
            content = reader.read(name)
            if name == "manifest.json":
                manifest = json.loads(content)
                manifest["tables"]["experiments"][experiment.id]["name"] = "different"
                content = json.dumps(manifest).encode()
            writer.writestr(name, content)
    barrier = Barrier(2)
    publish = remote_backend._import_records
    def simultaneous(state, tables):
        barrier.wait(timeout=15)
        publish(state, tables)
    monkeypatch.setattr(remote_backend, "_import_records", simultaneous)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(remote_backend.import_bundle, path, key=str(index))
                   for index, path in enumerate((incoming[0][0], changed))]
        outcomes = []
        for future in futures:
            try:
                outcomes.append(future.result(timeout=20).state)
            except Conflict:
                outcomes.append("conflict")
    assert sorted(outcomes) == ["conflict", "succeeded"]
    winner = outcomes.index("succeeded")
    assert [r["id"] for r in remote_backend.list_runs(RunQuery()).items] == [incoming[winner][1].id]
    assert remote_backend.get_experiment(experiment.id)["name"] == ("different" if winner else "concurrent")


def test_owner_deleted_during_upload_is_not_resurrected(remote_backend, tmp_path, monkeypatch):
    store = remote_backend
    experiment, episode, incoming = bundles(tmp_path, 1)
    store.create_experiment(experiment, key="experiment")
    store.create_episode(episode, key="episode")
    entered, release = Event(), Event()
    write = store._write_blob
    def paused(*args):
        entered.set()
        assert release.wait(20)
        return write(*args)
    monkeypatch.setattr(store, "_write_blob", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        importing = pool.submit(store.import_bundle, incoming[0][0], key="incoming")
        try:
            assert entered.wait(10)
            store.delete_experiment(experiment.id, key="delete")
            store.process_pending_operations()
        finally:
            release.set()
        with pytest.raises(Conflict, match="owner was deleted|Upload was fenced"):
            importing.result(timeout=10)
    assert store.list_runs(RunQuery()).items == []


def test_ray_worker_bundles_publish_concurrently_and_replay(remote_backend, tmp_path):
    from quorum.core.recording import code_fingerprint, environment_metadata
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.ray_execution import ingest_result
    from quorum.services.run_worker import run_worker
    from quorum.storage.models import uid
    from tests.test_ray_execution import job

    first = job()
    second = {**first, "run_id": uid()}
    tasks = [first, second]
    fingerprint, environment = code_fingerprint(), environment_metadata()
    results = [run_worker(task, fingerprint, environment, 10000000) for task in tasks]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(ingest_result, remote_backend, task, result, content, 10000000)
                   for task, (result, content) in zip(tasks, results)]
        for future in futures:
            assert future.result(timeout=20)["status"] == "completed"
    for task, (result, _) in zip(tasks, results):
        assert EngineReplay(remote_backend).replay(task["run_id"])["final_hash"] == result["final_hash"]


def test_bulk_publication_rolls_back_and_retries(remote_backend, tmp_path, monkeypatch):
    store = remote_backend
    _, _, incoming = bundles(tmp_path, 1)
    publish = store._import_records
    def failed(state, tables):
        publish(state, tables)
        raise OSError("interrupted after bulk inserts")
    with monkeypatch.context() as patch:
        patch.setattr(store, "_import_records", failed)
        with pytest.raises(OSError, match="interrupted"):
            store.import_bundle(incoming[0][0], key="retry")
    pending = store.get_operation("retry")
    assert pending.state == "pending" and store.list_runs(RunQuery()).items == []
    with store._transaction() as state:
        assert len(state["events"]) == len(state["record_payloads"]) == 0
    receipt = store.import_bundle(incoming[0][0], key="retry")
    assert receipt.operation_id == pending.operation_id and receipt.state == "succeeded"
    assert store.read_artifact(incoming[0][2].id) == b"content-0"
