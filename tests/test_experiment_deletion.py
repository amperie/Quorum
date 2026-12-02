import pytest

from quorum.storage.errors import NotFound
from quorum.storage.models import Analysis, ArtifactSpec, Episode, Experiment, Owner, Run
from tests.test_explorer_storage import explorer_store as explorer_store
from tests.test_run_deletion import deletion_api as deletion_api
from tests.test_run_deletion import wait_cleanup


@pytest.mark.parametrize("error,status,code", [
    ("dependency", 409, "conflict"), ("unavailable", 503, "unavailable"),
])
def test_deletion_reports_safe_storage_reason(deletion_api, monkeypatch, error, status, code):
    from quorum.storage.errors import DependencyConflict, Unavailable
    client, store, runs = deletion_api
    body, _ = preview(client, [runs[0].experiment_id])
    reason = "Surviving analysis depends on this run" if error == "dependency" else "Database operation timed out; refresh and retry."
    def fail(*args, **kwargs):
        raise (DependencyConflict if error == "dependency" else Unavailable)(reason)
    monkeypatch.setattr(store, "delete", fail)
    response = client.post('/api/v1/experiments/delete', json=body)
    assert response.status_code == status
    assert response.json()['error']['message'] == reason
    assert response.json()['error']['code'] == code
    assert store.get_run(runs[0].id)


def preview(client, ids):
    body = {"experiment_ids": ids}
    result = client.post('/api/v1/experiments/delete', json=body)
    assert result.status_code == 200, result.text
    return body | {"fingerprint": result.json()['data']['fingerprint']}, result.json()['data']


def test_bulk_experiment_delete_includes_owned_evidence_and_empty_experiment(deletion_api):
    client, store, runs = deletion_api
    empty = Experiment(name='Empty study', scenario='toy')
    store.create_experiment(empty, key=empty.id)
    episode = Episode(experiment_id=empty.id, episode_key='empty', seed='0')
    store.create_episode(episode, key=episode.id)
    spec = ArtifactSpec(owner=Owner(kind='experiment', id=empty.id), logical_name='report.txt')
    store.put_artifact(spec, b'report', key=spec.id)
    survivor = Experiment(name='Keep study', scenario='toy')
    store.create_experiment(survivor, key=survivor.id)
    body, plan = preview(client, [empty.id, runs[0].experiment_id])
    assert plan['run_count'] == 2 and plan['artifact_count'] == 3 and not plan['blockers']
    assert store.get_experiment(empty.id)  # Preview does not mutate.
    result = client.post('/api/v1/experiments/delete', json=body)
    assert result.status_code == 200
    wait_cleanup(client, result.json()['data']['operation_id'])
    wait_cleanup(client, client.post('/api/v1/experiments/delete', json=body).json()['data']['operation_id'])
    for id in body['experiment_ids']:
        with pytest.raises(NotFound):
            store.get_experiment(id)
    for run in runs:
        with pytest.raises(NotFound):
            store.get_run(run.id)
    with pytest.raises(NotFound):
        store.get_episode(episode.id)
    with pytest.raises(NotFound):
        store.get_artifact(spec.id)
    assert store.get_experiment(survivor.id)
    assert client.post('/api/v1/experiments/delete', json=body | {'experiment_ids': [survivor.id]}).status_code == 409


def test_experiment_delete_auth_staleness_and_active_runs(deletion_api):
    client, store, runs = deletion_api
    body, _ = preview(client, [runs[0].experiment_id])
    assert client.post('/api/v1/experiments/delete', json=body, headers={'Authorization': 'Bearer wrong'}).status_code == 401
    assert client.post('/api/v1/experiments/delete', json={'experiment_ids': []}).status_code == 400
    active = Run(experiment_id=runs[0].experiment_id, episode_id=runs[0].episode_id)
    store.create_run(active, key=active.id)
    assert client.post('/api/v1/experiments/delete', json=body).status_code == 409
    body, plan = preview(client, [active.experiment_id])
    assert 'active:' + active.id in plan['blockers']
    assert client.post('/api/v1/experiments/delete', json=body).status_code == 409
    assert all(store.get_run(r.id) for r in runs)


def test_experiment_delete_preserves_saved_analyses(deletion_api):
    client, store, runs = deletion_api
    analysis = Analysis(name='Keep analysis', code_hash='h', inputs={runs[0].id: 1})
    store.save_analysis(analysis, key=analysis.id)
    body, plan = preview(client, [runs[0].experiment_id])
    assert 'analysis:' + analysis.id in plan['blockers']
    assert client.post('/api/v1/experiments/delete', json=body).status_code == 409
    assert store.get_analysis(analysis.id)


def test_bulk_selection_resolves_internal_artifact_dependencies(deletion_api):
    client, store, runs = deletion_api
    other = Experiment(name='Dependent study', scenario='toy')
    store.create_experiment(other, key=other.id)
    source = store.list_artifacts(Owner(kind='run', id=runs[0].id))[0]
    dependent = ArtifactSpec(owner=Owner(kind='experiment', id=other.id),
                             logical_name='dependent.txt', dependencies=[source.id])
    store.put_artifact(dependent, b'dependent', key=dependent.id)
    body, plan = preview(client, [runs[0].experiment_id])
    assert 'artifact:' + dependent.id in plan['blockers']
    assert client.post('/api/v1/experiments/delete', json=body).status_code == 409
    body, plan = preview(client, [runs[0].experiment_id, other.id])
    assert not plan['blockers']
    wait_cleanup(client, client.post('/api/v1/experiments/delete', json=body).json()['data']['operation_id'])


def test_experiment_cleanup_retry_reuses_confirmed_selection(deletion_api, monkeypatch):
    import time

    client, store, runs = deletion_api
    body, _ = preview(client, [runs[0].experiment_id])
    original = store._delete_blob
    def fail(blob):
        raise OSError('Temporary outage')
    monkeypatch.setattr(store, '_delete_blob', fail)
    result = client.post('/api/v1/experiments/delete', json=body).json()['data']
    assert result['state'] == 'pending'
    wait_cleanup(client, result['operation_id'], retrying=True)
    monkeypatch.setattr(store, '_delete_blob', original)
    future = time.time() + 10000
    monkeypatch.setattr('quorum.storage.common.time.time', lambda: future)
    retry = client.post('/api/v1/experiments/delete', json=body).json()['data']
    assert retry['operation_id'] == result['operation_id']
    wait_cleanup(client, retry['operation_id'])
