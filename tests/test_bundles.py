import json
from zipfile import ZipFile

import pytest

from quorum.services.results import ResultsService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict, DependencyConflict, IntegrityError
from quorum.storage.models import EventQuery, RunQuery
from tests.storage_contract import artifact, commit, seed


@pytest.fixture
def source(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as backend:
        yield backend


def test_file_roundtrip_and_ui_boundary(source, tmp_path):
    _, _, run = seed(source)
    spec = artifact(source, run)
    batch, receipt = commit(source, run, artifact_ids=[spec.id])
    bundle = tmp_path / "bundle.zip"
    source.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "destination"})) as target:
        imported = target.import_bundle(bundle, key="import")
        assert target.import_bundle(bundle, key="import") == imported
        assert target.read_artifact(spec.id) == b"hello"
        assert target.get_run(run.id)["last_commit_hash"] == receipt.result["record_hash"]
        service = ResultsService(target, expected_store_id=target.health()["store_id"])
        assert service.inspect(run.id)["run"]["id"] == run.id
        assert service.download(spec.id)["content"] == b"hello"
        assert service.events(run.id).items
        assert service.runs().items
        with pytest.raises(Conflict):
            ResultsService(target, expected_store_id=source.health()["store_id"])


def test_export_reuses_one_snapshot_for_artifact_reads(source, tmp_path, monkeypatch):
    _, _, run = seed(source)
    for index in range(3):
        artifact(source, run, name=f"part-{index}", content=str(index).encode())
    original, snapshots = source.read_artifact, []
    def read(identity):
        snapshot = source._read_state.get()
        assert snapshot is not None
        snapshots.append(snapshot)
        return original(identity)
    monkeypatch.setattr(source, "read_artifact", read)
    source.export_bundle(tmp_path / "snapshot.zip")
    assert len(snapshots) == 3 and all(s is snapshots[0] for s in snapshots)


def test_graph_validation_streams_shared_payloads_and_preserves_legacy_literals(source, tmp_path, monkeypatch):
    from copy import deepcopy

    from quorum.storage.bundle import validate_graph
    from quorum.storage.models import CommitBatch, Event
    from quorum.storage.references import REF, RecordPool, unpack_rows
    _, _, run = seed(source)
    payload = {'type': 'example', 'version': 1,
               'fields': {'literal': {REF: 'literal'}, 'padding': 'x'*1000}}
    source.commit_transition(CommitBatch(run_id=run.id, seq=1, expected_revision=1,
        sim_time_us=0, state_hash='state', record_json={'shared': payload},
        events=[Event(sim_time_us=0, type='example', payload_json=payload)]), key='shared')
    path = tmp_path/'shared.zip'
    source.export_bundle(path)
    with ZipFile(path) as archive:
        packed = json.loads(archive.read('manifest.json'))['tables']
    legacy = deepcopy(packed)
    for table in ('run_commits', 'events'):
        legacy[table] = {r['id']: r for r in unpack_rows(packed, table, list(packed[table].values()))}
    legacy['record_payloads'] = {}
    validate_graph(legacy)
    monkeypatch.setattr(RecordPool, 'decode', lambda *a, **k: pytest.fail('expanded shared history'))
    validate_graph(packed)
    mixed = {**packed, 'events': legacy['events']}
    validate_graph(mixed)


def test_parallel_remote_import_is_bounded_and_preserves_bytes(source, remote_backend, tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(remote_backend, 'config', remote_backend.config.model_copy(update={
        'artifacts': remote_backend.config.artifacts.model_copy(update={'chunk_max_artifacts': 4})}))
    _, _, run = seed(source)
    specs = [artifact(source,run,name=f'blob-{i}',content=f'payload-{i}'.encode()) for i in range(16)]
    commit(source,run,artifact_ids=[a.id for a in specs])
    path = tmp_path/'parallel.zip'
    source.export_bundle(path)
    original = remote_backend._write_blob
    lock = threading.Lock()
    counts = dict(active=0, maximum=0)
    def write(blob, content):
        with lock:
            counts['active'] += 1
            counts['maximum'] = max(counts['maximum'],counts['active'])
        try:
            return original(blob,content)
        finally:
            with lock:
                counts['active'] -= 1
    monkeypatch.setattr(remote_backend,'_write_blob',write)
    receipt = remote_backend.import_bundle(path,key='parallel')
    assert 1 < counts['maximum'] <= remote_backend.config.artifacts.import_workers
    assert remote_backend.import_bundle(path,key='parallel') == receipt
    assert [remote_backend.read_artifact(a.id) for a in specs] == [f'payload-{i}'.encode() for i in range(16)]


def test_import_does_not_block_on_unrelated_pending_recording(source, tmp_path, monkeypatch):
    _, _, incoming = seed(source)
    commit(source, incoming)
    bundle = tmp_path / "incoming.zip"
    source.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        experiment, _, active = seed(target)
        with target._transaction(write=True) as state:
            state["experiments"][experiment.id]["version"] = "other"
            state["runs"][active.id]["recording_pending"] = True
        from quorum.storage import bundle as module
        validate = module.validate_graph
        def incoming_only(tables):
            assert active.id not in tables["runs"], "Import scanned an unrelated run's evidence"
            return validate(tables)
        with monkeypatch.context() as patch:
            patch.setattr(module, "validate_graph", incoming_only)
            target.import_bundle(bundle, key="incoming")
        assert target.get_run(incoming.id)["last_commit_seq"] == 1
        assert target.get_run(active.id)["recording_pending"] is True
        with pytest.raises(Conflict, match="pending raw recordings"):
            target.export_bundle(tmp_path / "still-pending.zip")


def test_cross_backend_roundtrip(source, remote_backend, tmp_path):
    _, _, run = seed(source)
    spec = artifact(source, run)
    _, receipt = commit(source, run, artifact_ids=[spec.id])
    first, second = tmp_path / "file.zip", tmp_path / "remote.zip"
    source.export_bundle(first)
    remote_backend.import_bundle(first, key="import")
    remote_backend.export_bundle(second)
    with create_backend(StorageConfig(file={"root": tmp_path / "returned"})) as returned:
        returned.import_bundle(second, key="return")
        assert returned.get_run(run.id)["last_commit_hash"] == receipt.result["record_hash"]
        assert returned.read_artifact(spec.id) == b"hello"
        assert returned.read_events(EventQuery(run_id=run.id)).items == source.read_events(EventQuery(run_id=run.id)).items


def test_corrupt_bundle_is_rejected_before_publication(source, tmp_path):
    _, _, run = seed(source)
    artifact(source, run)
    commit(source, run)
    original, corrupted = tmp_path / "original.zip", tmp_path / "corrupted.zip"
    source.export_bundle(original)
    with ZipFile(original) as reader, ZipFile(corrupted, "w") as writer:
        for name in reader.namelist():
            writer.writestr(name, b"wrong" if name.startswith("blobs/") else reader.read(name))
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        with pytest.raises(IntegrityError):
            target.import_bundle(corrupted, key="bad")
        assert target.list_runs(RunQuery()).items == []


@pytest.mark.parametrize("manifest", [None, [], "invalid", 1, True])
def test_non_object_bundle_manifest_is_rejected_without_mutation(source, tmp_path, manifest):
    path = tmp_path / "invalid.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
    before = source.health()
    with pytest.raises(IntegrityError):
        source.import_bundle(path, key="invalid-shape")
    assert source.health() == before


def test_import_retry_after_blob_write_failure_is_atomic(source, tmp_path, monkeypatch):
    _, _, run = seed(source)
    spec = artifact(source, run)
    commit(source, run)
    path = tmp_path / "export.zip"
    source.export_bundle(path)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        original = target._write_blob
        monkeypatch.setattr(target, "_write_blob", lambda *args: (_ for _ in ()).throw(OSError("injected")))
        with pytest.raises(OSError):
            target.import_bundle(path, key="retry")
        assert target.list_runs(RunQuery()).items == []
        monkeypatch.setattr(target, "_write_blob", original)
        target.import_bundle(path, key="retry")
        assert target.read_artifact(spec.id) == b"hello"


def test_import_into_origin_preserves_existing_identities(source, tmp_path):
    _, _, run = seed(source)
    artifact(source, run)
    commit(source, run)
    path = tmp_path / "export.zip"
    source.export_bundle(path)
    source.import_bundle(path, key="same-content")
    assert len(source.list_runs(RunQuery()).items) == 1


def test_import_rejects_event_index_tampering(source, tmp_path):
    _, _, run = seed(source)
    commit(source, run)
    original, changed = tmp_path / "original.zip", tmp_path / "changed.zip"
    source.export_bundle(original)
    with ZipFile(original) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    next(iter(manifest["tables"]["events"].values()))["payload_json"] = {"tampered": True}
    with ZipFile(changed, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        with pytest.raises(IntegrityError):
            target.import_bundle(changed, key="invalid")
        assert target.list_runs(RunQuery()).items == []


def test_import_requires_deletion_protecting_bindings(source, tmp_path):
    _, _, run = seed(source)
    spec = artifact(source, run)
    commit(source, run, artifact_ids=[spec.id])
    original, changed = tmp_path / "original.zip", tmp_path / "changed.zip"
    source.export_bundle(original)
    with ZipFile(original) as reader, ZipFile(changed, "w") as writer:
        manifest = json.loads(reader.read("manifest.json"))
        manifest["tables"]["commit_artifacts"] = {}
        for name in reader.namelist():
            writer.writestr(name, json.dumps(manifest) if name == "manifest.json" else reader.read(name))
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        with pytest.raises(DependencyConflict):
            target.import_bundle(changed, key="invalid")
        assert target.list_runs(RunQuery()).items == []


def test_import_rejects_unreferenced_blob_inventory(source, tmp_path):
    from quorum.storage.models import uid
    _, _, run = seed(source)
    artifact(source, run)
    commit(source, run)
    original, changed = tmp_path / "original.zip", tmp_path / "changed.zip"
    source.export_bundle(original)
    with ZipFile(original) as reader, ZipFile(changed, "w") as writer:
        manifest = json.loads(reader.read("manifest.json"))
        blob = dict(next(iter(manifest["tables"]["blobs"].values())), id=uid())
        manifest["tables"]["blobs"][blob["id"]] = blob
        for name in reader.namelist():
            writer.writestr(name, json.dumps(manifest) if name == "manifest.json" else reader.read(name))
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        with pytest.raises(IntegrityError):
            target.import_bundle(changed, key="invalid")
        assert target.list_runs(RunQuery()).items == []
