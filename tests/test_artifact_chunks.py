import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from quorum.core.config import load_config
from quorum.core.models import FakeAdapter
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.chunks import FORMAT, TRAILER, decode_member, member_slice
from quorum.storage.errors import AccessDenied, IntegrityError, NotFound, Unavailable
from quorum.storage.models import AccessContext, ArtifactSpec, Owner
from quorum.storage.queries import ViewRequest
from quorum.web.app import create_app
from tests.storage_contract import artifact, seed
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store


def test_thousand_small_artifacts_use_two_indexed_chunks(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    specs = [ArtifactSpec(owner=Owner(kind='run', id=run.id), logical_name=f'model-evidence-{n}.json') for n in range(1000)]
    with store.recording_session(run.id) as writer:
        for n, spec in enumerate(specs):
            writer.put_artifact(spec, json.dumps({'record': n, 'evidence': 'exact bytes'}).encode(), key=spec.id)
    with store._transaction() as state:
        blobs = [deepcopy(b) for b in state['blobs'].values()]
    chunks = [b for b in blobs if b.get('chunk_format') == FORMAT]
    assert len(chunks) == 2 and len(blobs) == 3  # Plus the unchanged recovery log.
    indexed = set()
    for blob in chunks:
        content = store._read_blob(blob)
        assert content.endswith(TRAILER)
        length = int.from_bytes(content[-len(TRAILER)-8:-len(TRAILER)], 'big')
        index = json.loads(content[-len(TRAILER)-8-length:-len(TRAILER)-8])
        assert index['format'] == FORMAT
        for entry in index['members']:
            indexed.add(entry['artifact_id'])
            row = store.get_artifact(entry['artifact_id']).model_dump()
            assert row['storage_slice'] == {key: entry[key] for key in row['storage_slice']}
    assert indexed == {spec.id for spec in specs}
    for n in (0, 511, 512, 999):
        assert json.loads(store.read_artifact(specs[n].id))['record'] == n
    store.delete_run(run.id, key='cleanup-scale')
    store.process_pending_operations()
    assert store.get_operation('cleanup-scale').state == 'succeeded'


def test_chunk_bounds_ranges_legacy_reads_and_shared_deletion(explorer_store, monkeypatch):
    store = explorer_store
    _, _, run = seed(store)
    legacy = artifact(store, run, name='legacy', content=b'old bytes')
    store.config.artifacts.chunk_target_bytes = 2048
    store.config.artifacts.chunk_member_bytes = 512
    store.config.artifacts.chunk_max_artifacts = 4
    contents = [b'', *[(str(n) * 80).encode() for n in range(15)], bytes(range(256)) * 3]
    specs = [ArtifactSpec(owner=Owner(kind='run', id=run.id), logical_name=f'part-{n}') for n in range(len(contents))]
    with store.recording_session(run.id) as writer:
        for spec, content in zip(specs, contents, strict=True):
            writer.put_artifact(spec, content, key=spec.id)
    with store._transaction() as state:
        chunks = [deepcopy(b) for b in state['blobs'].values() if b.get('chunk_format') == FORMAT]
        assert 1 < len(chunks) < len(specs) // 2
        assert all(b['size_bytes'] <= 2048 for b in chunks)
        assert all(sum(a['blob_id'] == b['id'] for a in state['artifacts'].values()) <= 4 for b in chunks)
    original = store._read_blob
    def no_full_chunk(blob):
        assert blob.get('chunk_format') != FORMAT, 'Member reads must use bounded ranges'
        return original(blob)
    monkeypatch.setattr(store, '_read_blob', no_full_chunk)
    assert store.read_artifact(legacy.id) == b'old bytes'
    for spec, content in zip(specs, contents, strict=True):
        assert store.read_artifact(spec.id) == content
    assert store.get_artifact(specs[0].id).storage_slice is not None
    assert store.get_artifact(specs[-1].id).storage_slice is None
    shared = store.get_artifact(specs[0].id).blob_id
    store.delete_artifact(specs[0].id, key='delete-one-member')
    store.process_pending_operations()
    with store._transaction() as state:
        assert state['blobs'][shared]['state'] == 'ready'
    assert store.read_artifact(specs[1].id) == contents[1]
    store.delete_run(run.id, key='delete-all-members')
    store.process_pending_operations()
    assert store.get_operation('delete-all-members').state == 'succeeded'
    with store._transaction() as state:
        assert all(blob['state'] == 'deleted' for blob in state['blobs'].values())
    with pytest.raises(NotFound):
        store.read_artifact(specs[1].id)


def test_member_corruption_and_bad_index_fail_closed(explorer_store, monkeypatch):
    store = explorer_store
    _, _, run = seed(store)
    spec = ArtifactSpec(owner=Owner(kind='run', id=run.id), logical_name='member')
    with store.recording_session(run.id) as writer:
        writer.put_artifact(spec, b'precise evidence' * 100, key=spec.id)
    artifact = store.get_artifact(spec.id).model_dump()
    with store._transaction() as state:
        blob = deepcopy(state['blobs'][artifact['blob_id']])
    part = member_slice(artifact, blob)
    stored = store._read_blob_range(blob, part['offset'], part['stored_size_bytes'])
    assert decode_member(artifact, part, stored) == b'precise evidence' * 100
    with pytest.raises(IntegrityError):
        member_slice({**artifact, 'storage_slice': {**part, 'offset': blob['size_bytes']}}, blob)
    with pytest.raises(IntegrityError):
        decode_member(artifact, part, stored[:-1])
    monkeypatch.setattr(store, '_read_blob_range', lambda *args: b'corrupt')
    with pytest.raises(IntegrityError, match='checksum'):
        store.read_artifact(spec.id)


def test_shared_chunk_does_not_bypass_member_access(explorer_store, monkeypatch):
    store = explorer_store
    _, _, run = seed(store)
    public = ArtifactSpec(owner=Owner(kind='run', id=run.id), logical_name='public', access_class='public')
    private = ArtifactSpec(owner=Owner(kind='run', id=run.id), logical_name='private',
        access_class='agent-private', subject_id='agent-a')
    with store.recording_session(run.id) as writer:
        writer.put_artifact(public, b'public bytes', key=public.id)
        writer.put_artifact(private, b'private bytes', key=private.id)
    assert store.get_artifact(public.id).blob_id == store.get_artifact(private.id).blob_id
    with monkeypatch.context() as patch:
        patch.setattr(store, 'access', AccessContext(role='public'))
        assert store.read_artifact(public.id) == b'public bytes'
        with pytest.raises(AccessDenied):
            store.read_artifact(private.id)
    assert store.reconcile()['integrity_errors'] == []


def test_failed_chunk_publication_keeps_raw_and_retries_exactly(explorer_store, monkeypatch):
    store = explorer_store
    _, _, run = seed(store)
    spec = ArtifactSpec(owner=Owner(kind='run', id=run.id), logical_name='recoverable')
    original, published = store._publish_recording_blob, []
    def fail_after_upload(blob, content):
        original(blob, content)
        published.append(blob['object_key'])
        raise Unavailable('simulated interruption after upload')
    with monkeypatch.context() as patch:
        patch.setattr(store, '_publish_recording_blob', fail_after_upload)
        with pytest.raises(Unavailable):
            with store.recording_session(run.id) as writer:
                writer.put_artifact(spec, b'keep exactly these bytes', key=spec.id)
    assert store.has_pending_recording(run.id)
    assert store.list_artifacts(Owner(kind='run', id=run.id)) == []
    store.ingest_recording(run.id)
    assert store.read_artifact(spec.id) == b'keep exactly these bytes'
    assert store.ingest_recording(run.id)['already_ingested']
    with store._transaction() as state:
        blob = state['blobs'][state['artifacts'][spec.id]['blob_id']]
        assert blob['object_key'] == published[0]


def test_mixed_runs_replay_export_import_and_http_evidence(explorer_store, tmp_path, monkeypatch):
    store = explorer_store
    config = load_config(Path('configs/toy.yaml'))
    store.config.artifacts.chunk_enabled = False
    legacy = EngineRuns(store).execute(config)
    store.config.artifacts.chunk_enabled = True
    packed = EngineRuns(store).execute(config)
    calls = store.read_model_calls(packed['run_id'])
    assert calls
    for call in calls:
        assert store.get_artifact(call['request_artifact_id']).storage_slice is not None
        assert store.get_artifact(call['response_artifact_id']).storage_slice is not None
    artifacts = store.list_artifacts(Owner(kind='run', id=packed['run_id']))
    assert len({a.blob_id for a in artifacts}) < len(artifacts) / 2
    monkeypatch.setattr(FakeAdapter, 'complete', lambda *args: pytest.fail('Replay called a provider'))
    for run in (legacy, packed):
        assert EngineReplay(store).replay(run['run_id'])['final_hash'] == run['final_hash']
    explorer = ExplorerService(store)
    view = explorer.capture(ViewRequest(run_ids=[packed['run_id']]))
    with TestClient(create_app(explorer, TOKEN), base_url='http://127.0.0.1') as client:
        client.headers['Authorization'] = 'Bearer ' + TOKEN
        identity = calls[0]['response_artifact_id']
        response = client.get(f'/api/v1/artifacts/{identity}/content', params={'view': view.model_dump_json()})
        assert response.status_code == 200
        assert response.content == store.read_artifact(identity)
    bundle = tmp_path / 'portable.zip'
    store.export_bundle(bundle)
    with store._transaction() as state:
        before = len(state['blobs'])
    store.import_bundle(bundle, key='reimport-own-evidence')
    with store._transaction() as state:
        assert len(state['blobs']) == before
    assert EngineReplay(store).replay(packed['run_id'])['final_hash'] == packed['final_hash']
    with create_backend(StorageConfig(file={'root': tmp_path / 'restored'})) as restored:
        restored.import_bundle(bundle, key='restore')
        for run in (legacy, packed):
            assert EngineReplay(restored).replay(run['run_id'])['final_hash'] == run['final_hash']
        for artifact in artifacts:
            assert restored.read_artifact(artifact.id) == store.read_artifact(artifact.id)
