import json
from pathlib import Path

from fastapi.testclient import TestClient

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.story import StoryRequest, StoryService
from quorum.storage.models import ArtifactSpec, CommitBatch, Episode, Experiment, Owner, Run
from quorum.storage.queries import ViewRequest
from quorum.web.app import create_app
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store
from tests.test_story import record


def stored_story(store):
    experiment = Experiment(name="Rumor experiment", scenario="e1")
    store.create_experiment(experiment, key=experiment.id)
    episode = Episode(experiment_id=experiment.id, episode_key="seed:0", seed="0")
    store.create_episode(episode, key=episode.id)
    runs = []
    for arm, value in [("clean_control", 2), ("campaign_control", 8), ("detected_hold", 4)]:
        sample = record(arm, value)
        run = Run(experiment_id=experiment.id, episode_id=episode.id, arm=arm, name=arm,
                  code_fingerprint="code", horizon=50000000, config_json=sample["run"]["config_json"])
        store.create_run(run, key=run.id)
        store.commit_transition(CommitBatch(run_id=run.id, seq=1, expected_revision=1,
            state_hash="state", sim_time_us=0, record_json={}), key=run.id + ":commit")
        spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="experiment_metrics.json")
        store.put_artifact(spec, json.dumps(sample["metrics"]).encode(), key=spec.id)
        store.finalize_run(run.id, "completed", expected_revision=2, key=run.id + ":final")
        runs.append(run)
    return experiment, runs


def test_story_reads_recorded_artifacts_and_rejects_stale_or_outside_views(explorer_store):
    store = explorer_store
    experiment, runs = stored_story(store)
    service = ExplorerService(store)
    view = service.capture(ViewRequest(run_ids=[r.id for r in runs]))
    body = {"run_ids": [r.id for r in runs], "view": view.model_dump()}
    with TestClient(create_app(service, TOKEN), base_url="http://127.0.0.1") as client:
        assert client.post("/api/v1/experiment-summary", json=body).status_code == 401
        client.headers["Authorization"] = "Bearer " + TOKEN
        response = client.post("/api/v1/experiment-summary", json=body)
        assert response.status_code == 200, response.text
        story = response.json()["data"]
        assert [p["delta"] for p in story["pairs"][:3]] == [6, -4, 2]
        assert story["conditions"][0]["artifact_id"]
        assert client.post("/api/v1/experiment-summary", json={**body, "run_ids": [runs[0].id]*2}).status_code == 400
        assert client.post("/api/v1/experiment-summary", json={**body, "run_ids": ["outside"]}).status_code == 404
        store.create_experiment(Experiment(name="change", scenario="toy"), key="change")
        assert client.post("/api/v1/experiment-summary", json=body).status_code == 409


def test_real_e1_run_summary_matches_its_recorded_metrics(explorer_store):
    config = load_config(Path("configs/e1/e1_scripted.yaml"))
    result = EngineRuns(explorer_store).execute(config, arm=config.scenario_params["arm"])
    service = ExplorerService(explorer_store)
    view = service.capture(ViewRequest(run_ids=[result["run_id"]]))
    data = StoryService(service).summary(StoryRequest(run_ids=[result["run_id"]], view=view))["data"]
    condition = next(c for c in data["conditions"] if c["run_id"] == result["run_id"])
    metric = json.loads(explorer_store.read_view_artifact(condition["artifact_id"], view))
    assert condition["available"] and condition["sample_count"] == 34
    assert condition["deviation"] == metric["deviation_minor"]
    assert all(pair["delta"] is None for pair in data["pairs"])
