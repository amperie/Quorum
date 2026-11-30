from pathlib import Path

from quorum.core.config import load_config
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.experiment_charts import ExperimentCharts
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import ArtifactSpec, Experiment, Owner, canonical


def test_experiment_chart_http_and_asset(tmp_path):
    from fastapi.testclient import TestClient

    from quorum.web.app import create_app
    from tests.test_explorer_http import TOKEN
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        exp = Experiment(name="Empty", scenario="toy_transfer")
        store.create_experiment(exp, key=exp.id)
        with TestClient(create_app(ExplorerService(store), TOKEN), base_url="http://127.0.0.1") as client:
            response = client.get(f"/api/v1/experiments/{exp.id}/charts", headers={"Authorization": f"Bearer {TOKEN}"})
            assert response.status_code == 200
            assert response.json()["data"]["run_count"] == 0
            assert client.get("/assets/experiment-charts.js").status_code == 200


def test_experiment_charts_cover_each_run_and_missing_metrics(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        manifest = EngineExperiments(store).execute(load_config(Path("configs/toy.yaml")), [0, 1])
        charts = ExperimentCharts(ExplorerService(store))
        catalog = charts.read(manifest["experiment_id"])["data"]
        assert catalog["run_count"] == 4
        assert catalog["metrics"]
        assert catalog["execution"]["status"] == "completed"
        for metric in catalog["metrics"]:
            data = charts.read(manifest["experiment_id"], metric["key"])["data"]
            assert {s["run_id"] for s in data["series"]} == {r["run_id"] for r in manifest["runs"]}
            assert {s["seed"] for s in data["series"]} == {"0", "1"}
        missing = charts.read(manifest["experiment_id"], "nonexistent")["data"]
        assert all(s["availability"] == "unavailable" for s in missing["series"])


def test_failed_experiment_exposes_manifest_without_imported_runs(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        exp = Experiment(name="Failed import", scenario="toy_transfer")
        store.create_experiment(exp, key=exp.id)
        manifest = {"status": "failed", "runs": [{"seed": 42, "status": "incomplete", "error": "Conflict"}]}
        store.put_artifact(ArtifactSpec(owner=Owner(kind="experiment", id=exp.id),
            logical_name="experiment.final.json", media_type="application/json"), canonical(manifest), key="manifest")
        data = ExperimentCharts(ExplorerService(store)).read(exp.id)["data"]
        assert data["execution"] == manifest
        assert data["run_count"] == 0 and data["metrics"] == []
