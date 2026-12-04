import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from quorum.core.config import load_config
from quorum.services.analysis_bundle import AnalysisBundle
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict, InvalidQuery
from quorum.storage.models import ArtifactSpec, Experiment, ModelCall, Owner, canonical
from quorum.web.app import create_app
from tests.storage_contract import artifact, commit, seed
from tests.test_explorer_http import TOKEN


@pytest.fixture
def store(tmp_path):
    with create_backend(StorageConfig(file={'root': tmp_path / 'store'})) as backend:
        yield backend


def rows(archive, path):
    return [json.loads(line) for line in archive.read(path).splitlines()]


def test_bundle_contains_scoped_paginated_evidence_and_information_spaces(store):
    manifest = EngineExperiments(store).execute(load_config(Path('configs/toy.yaml')), [0])
    other = Experiment(name='Unrelated experiment', scenario='toy')
    store.create_experiment(other, key=other.id)
    spec = ArtifactSpec(owner=Owner(kind='experiment', id=other.id), logical_name='excluded')
    store.put_artifact(spec, b'unrelated-secret-evidence', key=spec.id)
    # Force every multi-row query to paginate, including metric definitions.
    store.config.query.max_page_size = 1
    with AnalysisBundle(ExplorerService(store)).build(manifest['experiment_id']) as stream, ZipFile(stream) as archive:
        metadata = json.loads(archive.read('manifest.json'))
        assert metadata['run_count'] == 2
        assert set(metadata['files']) == set(archive.namelist()) - {'manifest.json'}
        for name, record in metadata['files'].items():
            content = archive.read(name)
            assert record == {'sha256': sha256(content).hexdigest(), 'size_bytes': len(content)}
            assert b'unrelated-secret-evidence' not in content
            assert other.id.encode() not in content
        assert 'Information spaces' in archive.read('README.md').decode()
        assert 'untrusted evidence' in archive.read('AI_INSTRUCTIONS.md').decode()
        runs = rows(archive, 'runs.jsonl')
        assert {run['id'] for run in runs} == {r['run_id'] for r in manifest['runs']}
        assert rows(archive, 'metric_definitions.jsonl')
        index = {a['id']: a for a in rows(archive, 'artifacts.jsonl')}
        assert any(a['logical_name'] == 'experiment.final.json' for a in index.values())
        for run in runs:
            prefix = f"runs/{run['id']}/"
            assert rows(archive, prefix + 'events.jsonl')
            assert rows(archive, prefix + 'state.jsonl')
            assert rows(archive, prefix + 'metrics.jsonl')
            for state in rows(archive, prefix + 'state.jsonl'):
                assert index[state['artifact_id']]['path'] in archive.namelist()
        assert len(archive.namelist()) == len(set(archive.namelist()))


def test_public_download_empty_failed_manifest_and_other_routes_stay_private(store):
    experiment = Experiment(name='Failed before recording', scenario='toy')
    store.create_experiment(experiment, key=experiment.id)
    spec = ArtifactSpec(owner=Owner(kind='experiment', id=experiment.id), logical_name='experiment.final.json')
    content = canonical({'status': 'failed', 'runs': [{'status': 'failed', 'seed': 3}]})
    store.put_artifact(spec, content, key=spec.id)
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url='http://127.0.0.1') as client:
        response = client.get(f'/api/v1/experiments/{experiment.id}/analysis-bundle.zip')
        assert response.status_code == 200
        assert response.headers['content-type'] == 'application/zip'
        assert 'attachment;' in response.headers['content-disposition']
        assert int(response.headers['content-length']) == len(response.content)
        with ZipFile(BytesIO(response.content)) as archive:
            assert rows(archive, 'runs.jsonl') == []
            artifact = rows(archive, 'artifacts.jsonl')[0]
            assert archive.read(artifact['path']) == content
        assert client.get(f'/api/v1/experiments/{experiment.id}').status_code == 401
        assert client.get('/api/v1/runs').status_code == 401
        assert client.get(f'/api/v1/experiments/{uuid4()}/analysis-bundle.zip').status_code == 404
        assert client.get('/api/v1/experiments/invalid/analysis-bundle.zip').status_code == 400


def test_bundle_failure_closes_temporary_file(store, monkeypatch):
    from tempfile import TemporaryFile

    experiment = Experiment(name='Empty', scenario='toy')
    store.create_experiment(experiment, key=experiment.id)
    stream = TemporaryFile(mode='w+b')
    monkeypatch.setattr('quorum.services.analysis_bundle.TemporaryFile', lambda **kwargs: stream)
    store.config.artifacts.max_bundle_bytes = 1
    with pytest.raises(InvalidQuery, match='byte budget'):
        AnalysisBundle(ExplorerService(store)).build(experiment.id)
    assert stream.closed


def test_bundle_preserves_private_prompts_failed_attempts_and_commit_status(store):
    experiment, _, run = seed(store)
    request = artifact(store, run, name='request.json', content=b'{"observation":"private cash"}',
                       access_class='agent-private', subject_id='buyer')
    response = artifact(store, run, name='response.json', content=b'{"action":"hold"}')
    failed = ModelCall(run_id=run.id, actor_id='buyer', decision_index=0, purpose='decision',
        provider='test', model_version='test-v1', request_hash='hash', status='timeout',
        request_artifact_id=request.id, error_json={'reason': 'timeout'})
    success = failed.model_copy(update={'id': str(uuid4()), 'attempt': 2, 'status': 'success',
                                       'response_artifact_id': response.id, 'error_json': None})
    store.record_model_call(failed, key=failed.id)
    store.record_model_call(success, key=success.id)
    commit(store, run, model_call_ids=[success.id])
    with AnalysisBundle(ExplorerService(store)).build(experiment.id) as stream, ZipFile(stream) as archive:
        calls = {call['id']: call for call in rows(archive, f'runs/{run.id}/models.jsonl')}
        assert calls[failed.id]['status'] == 'timeout' and not calls[failed.id]['committed']
        assert calls[success.id]['attempt'] == 2 and calls[success.id]['committed']
        private = next(a for a in rows(archive, 'artifacts.jsonl') if a['id'] == request.id)
        assert private['access_class'] == 'agent-private' and private['subject_id'] == 'buyer'
        assert archive.read(private['path']) == b'{"observation":"private cash"}'


def test_changed_revision_does_not_publish_mixed_bundle(store, monkeypatch):
    experiment = Experiment(name='Empty', scenario='toy')
    store.create_experiment(experiment, key=experiment.id)
    service = ExplorerService(store)
    original = store.get_public_context
    count = 0

    def changed():
        nonlocal count
        count += 1
        return {**original(), 'revision': count}

    monkeypatch.setattr(store, 'get_public_context', changed)
    with pytest.raises(Conflict, match='changed during export'):
        AnalysisBundle(service).build(experiment.id)


def test_failed_download_releases_generation_slot(store, monkeypatch):
    experiment = Experiment(name='Empty', scenario='toy')
    store.create_experiment(experiment, key=experiment.id)
    original = AnalysisBundle.build
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url='http://127.0.0.1') as client:
        def fail(*args):
            raise Conflict('Changed')
        monkeypatch.setattr(AnalysisBundle, 'build', fail)
        url = f'/api/v1/experiments/{experiment.id}/analysis-bundle.zip'
        assert client.get(url).status_code == 409
        monkeypatch.setattr(AnalysisBundle, 'build', original)
        assert client.get(url).status_code == 200


def test_compact_bundle_preserves_repeated_evidence_under_size_limit(store):
    from quorum.storage.models import CommitBatch, Event
    from quorum.storage.references import RecordPool

    experiment, _, run = seed(store)
    value = {'type': 'Observation', 'version': 1, 'fields': {'history': 'x' * 20000}}
    payload = {'observations': [value] * 80, 'literal': {'$quorum_record': 'not-a-reference'}}
    batch = CommitBatch(run_id=run.id, seq=1, expected_revision=store.get_run(run.id)['revision'], sim_time_us=1,
        state_hash='state', events=[Event(sim_time_us=1, type='tick', payload_json=payload)])
    store.commit_transition(batch, key='large')
    store.config.artifacts.max_bundle_bytes = 100000
    with AnalysisBundle(ExplorerService(store)).build(experiment.id) as stream, ZipFile(stream) as archive:
        assert json.loads(archive.read('manifest.json'))['format'] == 'quorum-analysis-v2'
        nodes = rows(archive, 'record_payloads.jsonl')
        pool = RecordPool({node['id']: node for node in nodes})
        events = rows(archive, f'runs/{run.id}/events.jsonl')
        assert pool.decode(events[0]['payload_json']) == payload
        commits = rows(archive, f'runs/{run.id}/commits.jsonl')
        assert commits[0]['events'] == [events[0]['id']]
        assert sum(info.file_size for info in archive.infolist()) < 100000
