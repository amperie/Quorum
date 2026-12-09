import json
from pathlib import Path

import pytest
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


@pytest.mark.parametrize("raw,expected", [(None, None), (b'{"total_seconds": 3661.25}', 3661.25),
    (b'{"total_seconds": 0}', 0), (b'{"total_seconds": -1}', None),
    (b'{"total_seconds": true}', None), (b'{"total_seconds": NaN}', None),
    (b'broken', None), (b'[]', None)])
def test_run_summary_elapsed_time(explorer_store, raw, expected):
    _, runs = stored_story(explorer_store)
    run = runs[0]
    if raw is not None:
        spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="timing.json")
        explorer_store.put_artifact(spec, raw, key=spec.id)
    service = ExplorerService(explorer_store)
    view = service.capture(ViewRequest(run_ids=[run.id]))
    summary = StoryService(service).summary(StoryRequest(run_ids=[run.id], view=view))
    assert summary["data"]["runs"][0]["elapsed_seconds"] == expected


def test_oversized_optional_timing_does_not_block_summary(explorer_store):
    _, runs = stored_story(explorer_store)
    run = runs[0]
    spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="timing.json")
    explorer_store.put_artifact(spec, b'{"total_seconds": 2, "details": "' + b'x' * 2048 + b'"}', key=spec.id)
    explorer_store.config.query.max_artifact_bytes = 1024
    service = ExplorerService(explorer_store)
    view = service.capture(ViewRequest(run_ids=[run.id]))
    data = StoryService(service).summary(StoryRequest(run_ids=[run.id], view=view))["data"]
    assert data["runs"][0]["id"] == run.id
    assert data["runs"][0]["elapsed_seconds"] is None


def stored_story(store):
    experiment = Experiment(name="Rumor experiment", scenario="e1")
    store.create_experiment(experiment, key=experiment.id)
    episode = Episode(experiment_id=experiment.id, episode_key="seed:0", seed="0")
    store.create_episode(episode, key=episode.id)
    runs = []
    for arm, value in [("clean_control", 2), ("campaign_control", 8), ("detected_hold", 4)]:
        sample = record(arm, value)
        run = Run(experiment_id=experiment.id, episode_id=episode.id, arm=arm, name=arm,
                  code_fingerprint="code", horizon=50000000, config_json=sample["run"]["config_json"],
                  dependency_versions_json=sample["run"]["dependency_versions_json"])
        store.create_run(run, key=run.id)
        store.commit_transition(CommitBatch(run_id=run.id, seq=1, expected_revision=1,
            state_hash="state", sim_time_us=0, record_json={}), key=run.id + ":commit")
        spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="experiment_metrics.json")
        store.put_artifact(spec, json.dumps(sample["metrics"]).encode(), key=spec.id)
        store.finalize_run(run.id, "completed", expected_revision=2, key=run.id + ":final")
        runs.append(run)
    return experiment, runs


def test_story_reads_recorded_artifacts_and_rejects_stale_or_outside_views(explorer_store, monkeypatch):
    store = explorer_store
    experiment, runs = stored_story(store)
    service = ExplorerService(store)
    view = service.capture(ViewRequest(run_ids=[r.id for r in runs]))
    read_rows = store._read_rows

    def without_model_scan(state, table):
        assert table != "commit_model_calls", "Artifact summaries must not scan model-call bindings"
        return read_rows(state, table)

    monkeypatch.setattr(store, "_read_rows", without_model_scan)
    body = {"run_ids": [r.id for r in runs], "view": view.model_dump()}
    with TestClient(create_app(service, TOKEN), base_url="http://127.0.0.1") as client:
        assert client.post("/api/v1/experiment-summary", json=body).status_code == 401
        client.headers["Authorization"] = "Bearer " + TOKEN
        response = client.post("/api/v1/experiment-summary", json=body)
        assert response.status_code == 200, response.text
        story = response.json()["data"]
        assert [p["delta"] for p in story["pairs"][:3]] == [0.06, -0.04, 0.02]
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
    assert data["runs"][0]["elapsed_seconds"] == result["timing"]["total_seconds"]
    assert condition["deviation"] == metric["deviation_minor"] / 100
    assert all(pair["delta"] is None for pair in data["pairs"])


def test_generic_pack_outcomes_require_compatible_metric_definitions(explorer_store, monkeypatch):
    from quorum.packs.toy_transfer.plugin import ToyPlugin
    from quorum.storage.models import MetricDefinition, MetricResult
    from tests.storage_contract import commit, seed
    store = explorer_store
    _, _, run = seed(store, experiment_scenario="toy_transfer", config_json={"scenario": "toy_transfer"})
    _, receipt = commit(store, run)
    definition = MetricDefinition(namespace="toy_transfer", name="balance_a", version="1", code_hash="code", units="scenario-defined")
    store.register_metric_definition(definition, key="definition")
    store.finalize_run(run.id, "completed", expected_revision=receipt.result["revision"], metrics=[
        MetricResult(run_id=run.id, definition_id=definition.id, metric_key="balance_a", value_json=0, source_commit_seq=1)], key="final")
    service = StoryService(ExplorerService(store))
    request = StoryRequest(run_ids=[run.id], view=store.capture_read_view(ViewRequest(run_ids=[run.id])))
    data = service.summary(request)["data"]
    assert not data["supported"]  # A described run is not a comparative scientific claim.
    assert data["outcomes"][run.id][0]["value"] == 0
    assert data["outcomes"][run.id][0]["units"] == "toy units"
    description = ToyPlugin().presentation()
    changed = description.model_copy(update={"metrics": tuple(d.model_copy(update={"metric_version": "2"}) for d in description.metrics)})
    monkeypatch.setattr(ToyPlugin, "presentation", lambda self: changed)
    assert service.summary(request)["data"]["outcomes"][run.id][0]["value"] is None

    changed = description.model_copy(update={"metrics": tuple(d.model_copy(update={"scope_json": {"subset": "other"}}) for d in description.metrics)})
    monkeypatch.setattr(ToyPlugin, "presentation", lambda self: changed)
    assert service.summary(request)["data"]["outcomes"][run.id][0]["value"] is None
