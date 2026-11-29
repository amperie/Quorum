"""Ten-agent example: CLI, durable records, metadata and both UI series."""
import json

from fastapi.testclient import TestClient

from quorum import config_cli
from quorum.services.explorer import ExplorerService
from quorum.services.overview import OverviewRequest, OverviewService, records
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Owner
from quorum.storage.queries import ViewRequest
from quorum.web.app import create_app


def test_ten_agent_efficiency_cli_and_api(tmp_path, monkeypatch, capsys):
    storage = StorageConfig(file={"root": tmp_path / "store"})
    monkeypatch.setattr(config_cli, "load_storage", lambda _: storage)
    assert config_cli.main(["configs/market/market_allocative_efficiency.yaml"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "completed"
    verify_recording(storage, result)


def verify_recording(storage, result):
    with create_backend(storage) as store:
        # Large ingestion journals otherwise get reparsed by every UI query.
        store.compact()
        run_id = result["run_id"]
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[run_id]))
        overview = OverviewService(explorer)
        summary = overview.run(OverviewRequest(run_id=run_id, view=view))["data"]
        assert len(summary["agents"]) == 10
        assert all(a["display_name"] and a["description"] and a["metadata"].get("purpose") for a in summary["agents"])
        assert len(list(records(overview.inspector, "events", run_id, view, filters={"type": "core.decided"}))) == 100
        assert not list(records(overview.inspector, "models", run_id, view))
        artifacts = {a.logical_name: a.id for a in store.list_artifacts(Owner(kind="run", id=run_id))}
        welfare = json.loads(store.read_artifact(artifacts["allocative_efficiency.json"]))
        assert welfare["maximum_surplus_minor"] == 20200
        assert welfare["trades"] and 0 < welfare["allocative_efficiency_percent"] <= 100
        assert all(9995 <= t["price_minor"] <= 10005 for t in welfare["trades"])
        assert len({t["price_minor"] for t in welfare["trades"]}) > 1
        assert welfare["realized_surplus_minor"] == sum(t["realized_surplus_minor"] for t in welfare["trades"])
        assert set(welfare["agent_surplus_minor"]) == {f"{side}_{i}" for side in ("buyer", "seller") for i in range(1, 6)}
        token = "efficiency-scale-" + "x" * 32
        with TestClient(create_app(explorer, token), base_url="http://127.0.0.1") as client:
            client.headers["Authorization"] = "Bearer " + token
            captured = client.post("/api/v1/read-views", json={"run_ids": [run_id]}).json()["data"]
            for key in ("allocative_efficiency_percent", "allocative_efficiency_slice_percent"):
                response = client.get(f"/api/v1/runs/{run_id}/metric-series", params={
                    "view": json.dumps(captured), "metric_key": "market." + key, "points": 200})
                assert response.status_code == 200
                points = response.json()["data"]["points"]
                assert len(points) == 100 and int(points[-1]["time_us"]) == 99_000_000
                assert all(p["event_id"] for p in points)
                if key == "allocative_efficiency_percent":
                    assert points[-1]["value"] == welfare[key]
                else:
                    assert points[0]["value"] is None
