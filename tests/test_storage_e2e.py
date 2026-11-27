"""Identical complete batch lifecycle through the public API of both stores."""

import json

import pytest

from quorum.storage.recording import RecordingAdapter
from quorum.storage.replay import ReplayAdapter
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import DependencyConflict, NotFound
from quorum.storage.models import (Analysis, ArtifactSpec, Checkpoint, CommitBatch, Episode,
                                 Event, Experiment, MetricDefinition, MetricResult, ModelCall,
                                 Owner, Run, RunQuery, StateRecord)
from quorum.services.analysis import AnalysisService
from quorum.services.results import MaintenanceService, ResultsService


@pytest.fixture(params=["file", "postgres_minio"])
def batch_store(request, tmp_path):
    if request.param == "postgres_minio":
        yield request.getfixturevalue("remote_backend")
    else:
        with create_backend(StorageConfig(file={"root": tmp_path / "batch"},
                                          maintenance={"orphan_grace_seconds": 0})) as backend:
            yield backend


def test_batch_record_query_replay_transfer_and_delete(batch_store, tmp_path):
    store = batch_store
    experiment = Experiment(name="batch", scenario="deterministic")
    store.create_experiment(experiment, key="experiment")
    definition = MetricDefinition(namespace="toy", name="score", version="1", code_hash="code", units="points")
    store.register_metric_definition(definition, key="definition")
    pairs, runs, payloads, episodes = [], [], [], []
    for episode_index, differences in enumerate([[2, 4], [10]]):
        episode = Episode(experiment_id=experiment.id, episode_key=str(episode_index), seed=str(episode_index))
        store.create_episode(episode, key=episode.id)
        episodes.append(episode)
        for seed, difference in enumerate(differences):
            pair = []
            for arm, score in [("control", difference), ("treatment", 0)]:
                run = Run(experiment_id=experiment.id, episode_id=episode.id, arm=arm,
                          continuation_seed=str(seed), capabilities_json={"checkpoint": True})
                store.create_run(run, key=run.id)
                payload = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="recorded",
                                       access_class="public")
                store.put_artifact(payload, b"recorded input and output", key=payload.id)
                call = ModelCall(run_id=run.id, actor_id="actor", decision_index=0, purpose="decision",
                                 request_hash="request", provider="fixture", model_version="1", status="success",
                                 request_artifact_id=payload.id, response_artifact_id=payload.id)
                store.record_model_call(call, key=call.id)
                recorder = RecordingAdapter(store, run.id, 0)
                batch = CommitBatch(run_id=run.id, seq=1, expected_revision=1, sim_time_us=1,
                                    state_hash="1", artifact_ids=[payload.id], model_call_ids=[call.id],
                                    events=[Event(sim_time_us=1, type="tick", access_class="public")])
                receipt = recorder.commit(batch, 1, key="commit-" + run.id)
                assert recorder.state == 1
                assert recorder.commit(batch, 1, key="commit-" + run.id) == receipt
                state = StateRecord(run_id=run.id, commit_seq=1, sim_time_us=1, kind="world", artifact_id=payload.id)
                store.record_state(state, key=state.id)
                metric = MetricResult(run_id=run.id, definition_id=definition.id, metric_key="score",
                                      source_commit_seq=1, value_json=score)
                store.finalize_run(run.id, "completed", expected_revision=receipt.result["revision"],
                                   metrics=[metric], required_artifacts=[payload.id], key="finish-" + run.id)
                pair.append(run.id)
                runs.append(run)
                payloads.append(payload)
            pairs.append(tuple(pair))
    summary = AnalysisService(store).paired_summary(pairs, "score")
    assert summary["estimate"] == 6.5  # Equal episode weighting: mean(mean(2,4),10).
    assert summary["episode_count"] == 2 and summary["continuation_pair_count"] == 3
    analysis = Analysis(name="paired batch", code_hash="code", inputs={r.id: 1 for r in runs}, result_json=summary)
    store.save_analysis(analysis, key=analysis.id)
    manifest = ArtifactSpec(owner=Owner(kind="run", id=runs[0].id), logical_name="checkpoint",
                            kind="checkpoint_manifest", dependencies=[payloads[0].id])
    store.put_artifact(manifest, json.dumps({"schema_version": 1, "artifacts": [payloads[0].id]}).encode(), key=manifest.id)
    checkpoint = Checkpoint(run_id=runs[0].id, commit_seq=1, sim_time_us=1, state_hash="1",
                            manifest_artifact_id=manifest.id, capabilities_json={"fork": True})
    store.register_checkpoint(checkpoint, key=checkpoint.id)
    child = Run(experiment_id=experiment.id, episode_id=episodes[0].id)
    store.create_child_run(child, checkpoint.id, {"arm": "branch"}, key=child.id)
    store.finalize_run(child.id, "incomplete", expected_revision=1, key="child-incomplete")
    ui = ResultsService(store, expected_store_id=store.health()["store_id"])
    assert len(ui.runs(filters={"experiment_id": experiment.id}).items) == 7
    assert ui.inspect(runs[0].id)["metrics"][0]["value_json"] == 2
    assert len(ui.events(runs[0].id).items) == 1
    assert ui.download(payloads[0].id)["content"] == b"recorded input and output"
    def transition(state, record, calls):
        assert calls[0]["response"] == b"recorded input and output"
        return state + 1
    assert ReplayAdapter(store).replay(runs[0].id, 0, transition, str) == 1
    bundle = tmp_path / "batch.zip"
    store.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "imported"})) as imported:
        imported.import_bundle(bundle, key="import-batch")
        assert AnalysisService(imported).paired_summary(pairs, "score") == summary
        assert imported.get_analysis(analysis.id)["result_json"] == summary
        assert imported.get_lineage(child.id)[0]["checkpoint_id"] == checkpoint.id
        assert ReplayAdapter(imported).replay(runs[0].id, 0, transition, str) == 1
    with pytest.raises(DependencyConflict):
        store.delete_run(runs[0].id, key="protected")
    receipt = store.delete_experiment(experiment.id, include_analyses=True, key="delete-batch")
    assert receipt.state == "pending"
    assert MaintenanceService(store).tick()["integrity_errors"] == []
    assert store.get_operation("delete-batch").state == "succeeded"
    assert store.delete_experiment(experiment.id, include_analyses=True, key="delete-batch").state == "succeeded"
    assert store.list_runs(RunQuery()).items == []
    for payload in payloads:
        with pytest.raises(NotFound):
            store.read_artifact(payload.id)
    assert store.health()["pending_jobs"] == 0
