from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.core.experiments import ArmSpec
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.explorer import ExplorerService
from quorum.services.navigation import hierarchy
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Episode, Experiment, Run
from quorum.storage.queries import DiscoveryQuery


@pytest.fixture
def store(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as backend:
        yield backend


def test_metadata_survives_execution_and_discovery(store):
    config = load_config(Path("configs/toy.yaml")).model_copy(update={
        "description": "Checks transfers with a fixed seed.", "display_name": "Transfer repetition"})
    result = EngineExperiments(store).execute(config, [0], name="Transfer study",
        description="Compare transfer policies.", arms=[ArmSpec(arm_id="reference", label="Reference",
        description="Unmodified transfer policy.")])
    assert result["status"] == "completed"
    explorer = ExplorerService(store)
    data = hierarchy(explorer, result["experiment_id"])["data"]
    assert data["experiment"]["description"] == "Compare transfer policies."
    assert data["experiment"]["name"] == "Transfer study"
    assert data["arms"] == [{"key": "reference", "label": "Reference", "description": "Unmodified transfer policy."}]
    assert data["runs"][0]["description"] == "Checks transfers with a fixed seed."
    assert data["runs"][0]["name"] == "Transfer repetition"
    assert explorer.discover(DiscoveryQuery(kind="experiments"))["data"][0]["description"] == "Compare transfer policies."
    assert explorer.discover(DiscoveryQuery())["data"][0]["description"] == "Checks transfers with a fixed seed."


def test_hierarchy_retains_empty_arms_and_distinct_episodes(store):
    experiment = Experiment(name="Legacy", scenario="unknown", config_json={"arms": [
        {"arm_id": "a", "label": "A", "description": "Reference."}, {"arm_id": "b"}]})
    store.create_experiment(experiment, key=experiment.id)
    for key in ("first", "second"):
        episode = Episode(experiment_id=experiment.id, episode_key=key, seed="0")
        store.create_episode(episode, key=episode.id)
        run = Run(experiment_id=experiment.id, episode_id=episode.id, arm="a")
        store.create_run(run, key=run.id)
    data = hierarchy(ExplorerService(store), experiment.id)["data"]
    assert {r["episode_key"] for r in data["runs"]} == {"first", "second"}
    assert [a["key"] for a in data["arms"]] == ["a", "b"]
    assert data["experiment"]["description"] == "No description recorded."
    assert all(r["description"] == "No run description recorded." for r in data["runs"])


def test_navigation_api_pages_without_loading_evidence_and_removes_deleted_runs(store, monkeypatch):
    from fastapi.testclient import TestClient

    from quorum.web.app import create_app
    from tests.test_explorer_http import TOKEN
    from tests.test_story_api import stored_story

    experiment, runs = stored_story(store)
    explorer = ExplorerService(store)
    explorer.context["limits"]["max_page_size"] = 1
    monkeypatch.setattr(store, "read_artifact", lambda *a, **k: pytest.fail("Navigation read evidence"))
    with TestClient(create_app(explorer, TOKEN), base_url="http://127.0.0.1") as client:
        path = f"/api/v1/experiments/{experiment.id}/navigation"
        assert client.get(path).status_code == 401
        client.headers["Authorization"] = "Bearer " + TOKEN
        result = client.get(path)
        assert result.status_code == 200, result.text
        assert len(result.json()["data"]["runs"]) == 3
        body = {"run_ids": [r.id for r in runs]}
        preview = client.post("/api/v1/runs/delete", json=body).json()["data"]
        result = client.post("/api/v1/runs/delete", json=body | {"fingerprint": preview["fingerprint"]})
        assert result.status_code == 200, result.text
        assert client.get(path).json()["data"]["runs"] == []
