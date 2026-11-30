import time

import pytest
from fastapi.testclient import TestClient

from quorum.services.explorer import ExplorerService
from quorum.storage.errors import NotFound
from quorum.storage.models import Analysis, Owner, Run
from quorum.web.app import create_app
from tests.storage_contract import artifact, commit, seed
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store


@pytest.fixture
def deletion_api(explorer_store):
    experiment, episode, first = seed(explorer_store)
    second = Run(experiment_id=experiment.id, episode_id=episode.id)
    explorer_store.create_run(second, key="second")
    for run in (first, second):
        _, receipt = commit(explorer_store, run, key=run.id)
        artifact(explorer_store, run, name=run.id)
        explorer_store.finalize_run(run.id, "completed", expected_revision=receipt.result["revision"], key="finish:" + run.id)
    with TestClient(create_app(ExplorerService(explorer_store), TOKEN), base_url="http://127.0.0.1") as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        yield client, explorer_store, [first, second]


def preview(client, runs):
    body = {"run_ids": [run.id for run in runs]}
    response = client.post("/api/v1/runs/delete", json=body)
    assert response.status_code == 200
    return {**body, "fingerprint": response.json()["data"]["fingerprint"]}, response.json()["data"]


def wait_cleanup(client, operation_id, *, retrying=False):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        response = client.get('/api/v1/deletions/' + operation_id)
        assert response.status_code == 200, response.text
        result = response.json()['data'][0]
        if result['retrying_objects'] if retrying else result['state'] == 'succeeded':
            return result
        time.sleep(.05)
    pytest.fail('Deletion cleanup did not reach the expected state')


@pytest.mark.parametrize("count", [1, 2])
def test_delete_cleanup_and_idempotent_retry(deletion_api, count):
    client, store, runs = deletion_api
    body, plan = preview(client, runs[:count])
    assert not plan["blockers"] and int(plan["artifact_count"]) == count
    assert store.get_run(runs[0].id)  # Preview does not mutate.
    response = client.post("/api/v1/runs/delete", json=body)
    assert response.status_code == 200
    wait_cleanup(client, response.json()["data"]["operation_id"])
    assert client.post("/api/v1/runs/delete", json=body).json()["data"]["state"] == "succeeded"
    for run in runs[:count]:
        with pytest.raises(NotFound):
            store.get_run(run.id)
    assert store.get_experiment(runs[0].experiment_id)
    if count == 1:
        assert store.get_run(runs[1].id)
        survivor = store.list_artifacts(Owner(kind="run", id=runs[1].id))[0]
        assert store.read_artifact(survivor.id) == b"hello"


def test_delete_auth_validation_stale_preview_and_analysis_blocker(deletion_api):
    client, store, runs = deletion_api
    body, _ = preview(client, runs)
    assert client.post("/api/v1/runs/delete", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post("/api/v1/runs/delete", json={"run_ids": []}).status_code == 400
    store.save_analysis(Analysis(name="retained", code_hash="h", inputs={runs[0].id: 1}), key="analysis")
    assert client.post("/api/v1/runs/delete", json=body).status_code == 409
    body, plan = preview(client, runs)
    assert plan["blockers"][0].startswith("analysis:")
    assert client.post("/api/v1/runs/delete", json=body).status_code == 409
    assert all(store.get_run(run.id) for run in runs)


def test_active_run_blocks_entire_selection(deletion_api):
    client, store, runs = deletion_api
    active = Run(experiment_id=runs[0].experiment_id, episode_id=runs[0].episode_id)
    store.create_run(active, key="active")
    body, plan = preview(client, [*runs, active])
    assert "active:" + active.id in plan["blockers"]
    assert client.post("/api/v1/runs/delete", json=body).status_code == 409
    assert all(store.get_run(run.id) for run in runs)


def test_pending_cleanup_can_retry_same_confirmation(deletion_api, monkeypatch):
    import time

    client, store, runs = deletion_api
    body, _ = preview(client, runs)
    remove = store._delete_blob
    def unavailable(blob):
        raise OSError("temporary object outage")
    monkeypatch.setattr(store, "_delete_blob", unavailable)
    result = client.post("/api/v1/runs/delete", json=body)
    assert result.status_code == 200 and result.json()["data"]["state"] == "pending"
    wait_cleanup(client, result.json()["data"]["operation_id"], retrying=True)
    monkeypatch.setattr(store, "_delete_blob", remove)
    future = time.time() + 10000
    monkeypatch.setattr("quorum.storage.common.time.time", lambda: future)
    retried = client.post("/api/v1/runs/delete", json=body)
    assert retried.status_code == 200
    wait_cleanup(client, retried.json()["data"]["operation_id"])
    assert retried.json()["data"]["operation_id"] == result.json()["data"]["operation_id"]
