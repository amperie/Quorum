
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from quorum.services.explorer import ExplorerService
from quorum.storage.queries import ViewRequest
from quorum.web.app import create_app
from quorum.web.models import wire
from tests.storage_contract import artifact, commit, seed
from tests.test_explorer_storage import explorer_store as explorer_store

TOKEN = "test-only-explorer-token-" * 2


def test_persistent_browser_session_expiry_and_disconnect(api, monkeypatch):
    import time
    client, store, _, _, _ = api
    response = client.post("/api/v1/session")
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Max-Age=2592000" in cookie and "SameSite=strict" in cookie
    del client.headers["Authorization"]
    assert client.get("/api/v1/context").status_code == 401
    client.headers["X-Quorum-Client"] = "browser"
    assert client.get("/api/v1/context").status_code == 200
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url="http://127.0.0.1") as restarted:
        restarted.cookies.update(client.cookies)
        assert restarted.get("/api/v1/context", headers={"X-Quorum-Client": "browser"}).status_code == 200
    future = time.time() + 31 * 86400
    with monkeypatch.context() as patch:
        patch.setattr("quorum.web.app.time.time", lambda: future)
        assert client.get("/api/v1/context").status_code == 401
    assert client.delete("/api/v1/session").status_code == 200
    assert client.get("/api/v1/context").status_code == 401


@pytest.fixture
def api(explorer_store):
    experiment, episode, run = seed(explorer_store, name="Visible run")
    commit(explorer_store, run)
    output = artifact(explorer_store, run, content=b"<script>not executable</script>")
    service = ExplorerService(explorer_store)
    view = service.capture(ViewRequest(run_ids=[run.id]))
    with TestClient(create_app(service, TOKEN), base_url="http://127.0.0.1", raise_server_exceptions=False) as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        yield client, explorer_store, run, view.model_dump_json(), output


def test_http_discovery_evidence_download_and_schema(api):
    client, store, run, view, output = api
    assert client.get("/api/v1/context").status_code == 200
    runs = client.get("/api/v1/runs", params={"search": "VISIBLE"}).json()
    assert runs["data"][0]["id"] == run.id
    assert isinstance(runs["meta"]["revision"], str)
    detail = client.get(f"/api/v1/runs/{run.id}", params={"view": view})
    assert detail.status_code == 200 and detail.json()["data"]["last_commit_seq"] == "1"
    events = client.get(f"/api/v1/runs/{run.id}/timeline", params={"view": view}).json()
    event = events["data"][0]
    assert event["seq"] == "1"
    assert client.get(f"/api/v1/runs/{run.id}/events/{event['id']}", params={"view": view}).status_code == 200
    download = client.get(f"/api/v1/artifacts/{output.id}/content", params={"view": view})
    assert download.content.startswith(b"<script>") and download.headers["content-disposition"].startswith("attachment")
    assert download.headers["x-content-type-options"] == "nosniff"
    schema = client.get("/openapi.json").json()
    assert "DiscoveryParams" in str(schema) or "search" in str(schema)
    assert schema["paths"]["/api/v1/read-views"]["post"]["security"]
    assert client.post("/api/v1/read-views", json={"run_ids": [run.id]}).status_code == 200


def test_access_unknown_queries_and_sanitized_errors(api, monkeypatch):
    client, store, run, view, output = api
    assert client.get("/api/v1/context", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/v1/runs", params={"role": "researcher"}).status_code == 400
    assert client.get("/api/v1/runs", params={"filters": '{"unknown":"x"}'}).status_code == 400
    assert client.get(f"/api/v1/experiments/{run.experiment_id}/episodes", params={"filters": '[]'}).status_code == 400
    assert client.get(f"/api/v1/runs/{run.id}", params={"view": "invalid"}).status_code == 400
    monkeypatch.setattr(store, "discover", lambda *args: (_ for _ in ()).throw(RuntimeError("secret-password")))
    response = client.get("/api/v1/runs")
    assert response.status_code == 500 and "secret-password" not in response.text


def test_http_stale_view_and_byte_limit(api):
    client, store, run, view, output = api
    commit(store, run, 2)
    response = client.get(f"/api/v1/runs/{run.id}/timeline", params={"view": view})
    assert response.status_code == 409 and response.json()["error"]["retryable"]
    assert client.post("/api/v1/read-views", content=b"x" * 65537).status_code == 413
    assert client.post("/api/v1/read-views", content=b"x" * 65537, headers={"content-length": "1"}).status_code == 413
    assert client.get("/missing-route").json()["error"]["request_id"]
    assert client.get("/api/v1/context", headers={"host": "attacker.example"}).status_code == 400


def test_wire_preserves_large_counters_and_metric_numbers():
    assert wire({"sim_time_us": 2**60, "value_json": 1.25, "ok": True}) == {"sim_time_us": str(2**60), "value_json": 1.25, "ok": True}


def test_response_budget_and_read_only_routes(api):
    client, store, run, view, output = api
    assert client.delete(f"/api/v1/runs/{run.id}").status_code == 405
    with TestClient(create_app(ExplorerService(store), TOKEN, max_response_bytes=64), base_url="http://127.0.0.1") as limited:
        result = limited.get("/api/v1/context", headers={"Authorization": "Bearer " + TOKEN})
        assert result.status_code == 413
