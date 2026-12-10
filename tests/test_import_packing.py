import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import AccessDenied, Conflict, IntegrityError
from quorum.storage.models import AccessContext, ArtifactSpec, Owner, RunQuery
from tests.storage_contract import seed


@pytest.fixture(params=[32, 2120])
def packed_bundle(tmp_path, request):
    with create_backend(StorageConfig(file={'root': tmp_path / 'source'})) as source:
        _, _, run = seed(source)
        contents = {f'evidence-{i}': f'exact bytes {i}'.encode() for i in range(request.param)}
        contents.update({'model-a-record.json': b'{"request":{"prompt":"hello"},"response":"world"}',
                         'model-a-request.json': b'{"prompt":"hello"}', 'empty': b''})
        specs = {name: ArtifactSpec(owner=Owner(kind='run', id=run.id), logical_name=name,
                                   access_class='agent-private', subject_id='A') for name in contents}
        with source.recording_session(run.id) as writer:
            for name, spec in specs.items():
                writer.put_artifact(spec, contents[name], key=spec.id)
        path = tmp_path / 'run.zip'
        source.export_bundle(path)
    return path, run, specs, contents


def test_import_uploads_only_final_objects_and_reuses_them(packed_bundle, tmp_path, monkeypatch):
    path, run, specs, contents = packed_bundle
    with create_backend(StorageConfig(file={'root': tmp_path / 'target'})) as target:
        writes, reads = [], []
        write, read = target._write_blob, target._read_blob
        def record_write(blob, content):
            writes.append(blob.copy())
            return write(blob, content)
        def record_read(blob):
            reads.append(blob['id'])
            return read(blob)
        monkeypatch.setattr(target, '_write_blob', record_write)
        monkeypatch.setattr(target, '_read_blob', record_read)
        receipt = target.import_bundle(path, key='packed')
        # Five bounded chunks replace thousands of individual uploads; the raw
        # journal may share a chunk or remain one additional standalone object.
        expected = (len(contents) - 1 + 511) // 512
        assert expected <= len(writes) <= expected + 1
        assert len(reads) == len(writes)  # Verification only, no read-back compaction.
        assert len({b['id'] for b in writes}) == len(writes)
        with target._transaction() as state:
            assert not state['object_jobs']
            assert all(b['state'] == 'ready' for b in state['blobs'].values())
        assert target.import_bundle(path, key='packed') == receipt
        before = len(writes)
        target.import_bundle(path, key='again')
        assert len(writes) == before
        with target.read_session():
            for name, spec in specs.items():
                assert target.read_artifact(spec.id) == contents[name]
        request = target.get_artifact(specs['model-a-request.json'].id)
        record = target.get_artifact(specs['model-a-record.json'].id)
        assert request.storage_projection is not None and request.blob_id == record.blob_id
        monkeypatch.setattr(target, 'access', AccessContext(role='public'))
        with pytest.raises(AccessDenied):
            target.read_artifact(request.id)


def test_failed_final_object_verification_is_atomic_and_retry_keeps_layout(packed_bundle, tmp_path, monkeypatch):
    path, run, specs, contents = packed_bundle
    with create_backend(StorageConfig(file={'root': tmp_path / 'target'})) as target:
        with monkeypatch.context() as patch:
            patch.setattr(target, '_read_blob', lambda blob: b'corrupt')
            with pytest.raises(IntegrityError):
                target.import_bundle(path, key='retry')
        assert not target.list_runs(RunQuery()).items
        with target._transaction() as state:
            reserved = set(state['blobs'])
        # Resuming uses the original packing settings even if the config changed.
        monkeypatch.setattr(target, 'config', target.config.model_copy(update={
            'artifacts': target.config.artifacts.model_copy(update={'chunk_max_artifacts': 1})}))
        target.import_bundle(path, key='retry')
        with target._transaction() as state:
            assert set(state['blobs']) == reserved
        assert target.read_artifact(specs['empty'].id) == b''


@pytest.mark.parametrize('enabled', [False, True])
def test_import_bounds_and_portable_roundtrip(tmp_path, enabled):
    from tests.storage_contract import artifact
    with create_backend(StorageConfig(file={'root': tmp_path / 'source'})) as source:
        _, _, run = seed(source)
        payloads = [bytes(range(256)) * 8, b'', b'one', b'two']
        specs = [artifact(source, run, str(i), content) for i, content in enumerate(payloads)]
        path = tmp_path / 'source.zip'
        source.export_bundle(path)
    config = StorageConfig(file={'root': tmp_path / 'target'}, artifacts={
        'chunk_enabled': enabled, 'chunk_target_bytes': 1024, 'chunk_member_bytes': 64, 'chunk_max_artifacts': 2})
    with create_backend(config) as target:
        target.import_bundle(path, key='bounds')
        with target._transaction() as state:
            for blob in state['blobs'].values():
                if blob.get('chunk_format'):
                    assert blob['size_bytes'] <= 1024
        assert target.get_artifact(specs[0].id).storage_slice is None
        assert bool(target.get_artifact(specs[1].id).storage_slice) == enabled
        exported = tmp_path / 'packed.zip'
        target.export_bundle(exported)
    with create_backend(StorageConfig(file={'root': tmp_path / 'restored'})) as restored:
        restored.import_bundle(exported, key='restore')
        assert [restored.read_artifact(s.id) for s in specs] == payloads


def test_legacy_pending_import_resumes_and_rejects_changed_input(tmp_path, monkeypatch):
    from quorum.storage.blob_codec import prepare
    from tests.storage_contract import artifact
    with create_backend(StorageConfig(file={'root': tmp_path / 'source'})) as source:
        _, _, run = seed(source)
        spec = artifact(source, run)
        path = tmp_path / 'source.zip'
        source.export_bundle(path)
        artifact(source, run, 'extra', b'different')
        changed = tmp_path / 'changed.zip'
        source.export_bundle(changed)
    with create_backend(StorageConfig(file={'root': tmp_path / 'target'})) as target:
        with monkeypatch.context() as patch:
            patch.setattr('quorum.storage.import_packing.pack_import',
                          lambda tables, contents, *args: {k: prepare(v) for k, v in contents.items()})
            patch.setattr(target, '_write_blob', lambda *args: (_ for _ in ()).throw(OSError('interrupted')))
            with pytest.raises(OSError):
                target.import_bundle(path, key='legacy')
        with target._transaction(write=True) as state:
            pending = next(op for op in state['operations'].values() if op['key'] == 'legacy')
            pending['result'].pop('packing')
        target.import_bundle(path, key='legacy')
        assert target.read_artifact(spec.id) == b'hello'
        assert target.get_artifact(spec.id).storage_slice is None
        with pytest.raises(Conflict, match='different content'):
            target.import_bundle(changed, key='legacy')


def test_concurrent_reservation_with_different_layout_fails_before_transfer(tmp_path, monkeypatch):
    from tests.storage_contract import artifact
    with create_backend(StorageConfig(file={'root': tmp_path / 'source'})) as source:
        _, _, run = seed(source)
        specs = [artifact(source, run, str(i), str(i).encode()) for i in range(3)]
        path = tmp_path / 'source.zip'
        source.export_bundle(path)
    with create_backend(StorageConfig(file={'root': tmp_path / 'target'})) as target:
        mutation = target._mutation
        def race(kind, *args, **kwargs):
            # Another importer reserves this key after our local preparation,
            # but fails before publishing bytes or run metadata.
            with monkeypatch.context() as patch:
                patch.setattr(target, '_mutation', mutation)
                patch.setattr(target, 'config', target.config.model_copy(update={
                    'artifacts': target.config.artifacts.model_copy(update={'chunk_max_artifacts': 1})}))
                patch.setattr(target, '_write_blob', lambda *args: (_ for _ in ()).throw(OSError('interrupted')))
                with pytest.raises(OSError):
                    target.import_bundle(path, key='race')
            return mutation(kind, *args, **kwargs)
        with monkeypatch.context() as patch:
            patch.setattr(target, '_mutation', race)
            patch.setattr(target, '_write_blob', lambda *args: pytest.fail('uploaded a mismatched layout'))
            with pytest.raises(Conflict, match='different packing layout'):
                target.import_bundle(path, key='race')
        assert not target.list_runs(RunQuery()).items
        target.import_bundle(path, key='race')
        assert [target.read_artifact(s.id) for s in specs] == [b'0', b'1', b'2']


def test_oversized_encoded_member_falls_back_without_losing_neighbors(tmp_path):
    import random

    from tests.storage_contract import artifact
    with create_backend(StorageConfig(file={'root': tmp_path / 'source'})) as source:
        _, _, run = seed(source)
        payloads = [b'first', random.Random(42).randbytes(1500), b'last']
        specs = [artifact(source, run, str(i), value) for i, value in enumerate(payloads)]
        path = tmp_path / 'source.zip'
        source.export_bundle(path)
    with create_backend(StorageConfig(file={'root': tmp_path / 'target'}, artifacts={
            'chunk_target_bytes': 1024, 'chunk_member_bytes': 2048})) as target:
        target.import_bundle(path, key='overflow')
        assert target.get_artifact(specs[1].id).storage_slice is None
        assert [target.read_artifact(s.id) for s in specs] == payloads


def test_request_projection_does_not_cross_access_boundaries(tmp_path):
    from tests.storage_contract import artifact
    with create_backend(StorageConfig(file={'root': tmp_path / 'source'})) as source:
        _, _, run = seed(source)
        artifact(source, run, 'model-a-record.json', b'{"prompt":"hello","secret":"private"}',
                 access_class='agent-private', subject_id='A')
        request = artifact(source, run, 'model-a-request.json', b'hello', access_class='public')
        path = tmp_path / 'source.zip'
        source.export_bundle(path)
    with create_backend(StorageConfig(file={'root': tmp_path / 'target'})) as target:
        target.import_bundle(path, key='access')
        assert target.get_artifact(request.id).storage_projection is None
        target.access = AccessContext(role='public')
        assert target.read_artifact(request.id) == b'hello'
