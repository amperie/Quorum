"""The same public contract must hold for both physical backends."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict, DependencyConflict, InvalidQuery, UnsupportedCapability
from quorum.storage.models import (
    Analysis,
    ArtifactSpec,
    Checkpoint,
    Episode,
    MetricDefinition,
    MetricResult,
    ModelCall,
    Owner,
    Run,
    RunQuery,
    StateRecord,
)
from tests.storage_contract import artifact, commit, seed


@pytest.fixture(params=["file", "remote"])
def store(request, tmp_path):
    if request.param == "remote":
        yield request.getfixturevalue("remote_backend")
    else:
        with create_backend(StorageConfig(file={"root": tmp_path / "store"}, maintenance={"orphan_grace_seconds": 0})) as backend:
            yield backend


def test_metadata_and_pagination(store):
    experiment, episode, run = seed(store)
    store.create_run(Run(experiment_id=experiment.id, episode_id=episode.id), key="other")
    page = store.list_runs(RunQuery(limit=1, filters={"experiment_id": experiment.id, "scenario": "toy"}))
    assert page.next_cursor
    assert store.list_runs(RunQuery(limit=1, filters={"experiment_id": experiment.id, "scenario": "toy"}, cursor=page.next_cursor)).items
    before = store.get_run(run.id)["config_hash"]
    store.update_run_metadata(run.id, {"user": {"notes": "reviewed"}}, expected_revision=1, key="metadata")
    assert store.get_run(run.id)["config_hash"] == before
    with pytest.raises(Conflict):
        store.update_run_metadata(run.id, {}, expected_revision=1, key="stale")
    with pytest.raises(ValueError):
        store.update_run_metadata(run.id, {"unknown": {"x": 1}}, expected_revision=2, key="unknown")


def test_model_state_metrics_and_analysis_dependencies(store):
    _, _, run = seed(store)
    prompt = artifact(store, run, "prompt")
    response = artifact(store, run, "response", content=b"answer")
    call = ModelCall(run_id=run.id, actor_id="actor", decision_index=0, purpose="decision", request_hash="hash",
                     provider="fake", model_version="1", status="success", request_artifact_id=prompt.id,
                     response_artifact_id=response.id)
    store.record_model_call(call, key="model")
    batch, receipt = commit(store, run, model_call_ids=[call.id], artifact_ids=[prompt.id])
    store.record_state(StateRecord(run_id=run.id, commit_seq=1, sim_time_us=1, kind="world", artifact_id=response.id), key="state")
    definition = MetricDefinition(namespace="toy", name="score", version="1", code_hash="h", units="points")
    store.register_metric_definition(definition, key="metric-def")
    result = MetricResult(run_id=run.id, definition_id=definition.id, metric_key="score", source_commit_seq=1,
                          missing_reason="not measured")
    store.finalize_run(run.id, "completed", expected_revision=receipt.result["revision"], metrics=[result], key="finish")
    analysis = Analysis(name="comparison", code_hash="code", inputs={run.id: 1})
    store.save_analysis(analysis, key="analysis")
    assert store.read_metrics(run.id)[0]["value_json"] is None
    assert len(store.read_state(run.id)) == len(store.read_model_calls(run.id)) == 1
    with pytest.raises(DependencyConflict):
        store.delete_run(run.id, key="blocked")
    store.delete_run(run.id, include_analyses=True, key="delete")
    store.process_pending_operations()
    assert store.get_operation("delete").state == "succeeded"


@pytest.mark.parametrize("bulk", [False, True])
def test_lineage_and_subtree_cleanup(store, bulk):
    experiment, episode, parent = seed(store, capabilities_json={"checkpoint": True})
    commit(store, parent)
    snapshot = artifact(store, parent, "snapshot", content=b'{"schema_version":1,"artifacts":[]}', kind="checkpoint_manifest")
    checkpoint = Checkpoint(run_id=parent.id, commit_seq=1, sim_time_us=1, state_hash="state-1",
                            manifest_artifact_id=snapshot.id, capabilities_json={"fork": True})
    store.register_checkpoint(checkpoint, key="checkpoint")
    child = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_child_run(child, checkpoint.id, {"seed": "changed"}, key="child")
    commit(store, child, key="child-commit")
    assert store.get_lineage(child.id)[0]["inherited_through_seq"] == 1
    if bulk:
        assert store.plan_delete(run_ids=[parent.id]).blockers == ["child:" + child.id]
        plan = store.plan_delete(run_ids=[parent.id, child.id])
        assert not plan.blockers
        store.delete(plan, key="tree")
    else:
        store.delete_run(parent.id, subtree=True, key="tree")
    store.process_pending_operations()
    assert store.get_operation("tree").state == "succeeded"


def test_explicit_unsupported_queries(store):
    with pytest.raises(UnsupportedCapability):
        store.optional_query("vector_search")
    with pytest.raises(InvalidQuery):
        store.list_runs(RunQuery(filters={"arbitrary_sql": "SELECT 1"}))


def test_independent_instances_serialize_idempotent_updates(store):
    _, _, run = seed(store)
    def update(_):
        with create_backend(store.config) as second:
            return second.update_run_metadata(run.id, {"user": {"notes": "concurrent"}}, expected_revision=1, key="update")
    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = list(pool.map(update, range(3)))
    assert len({r.operation_id for r in receipts}) == 1


def test_delete_fences_an_inflight_upload(store, monkeypatch):
    _, _, run = seed(store)
    spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="late")
    waiting, proceed = Event(), Event()
    original = store._write_blob
    def delayed(blob, content):
        waiting.set()
        assert proceed.wait(15)
        return original(blob, content)
    monkeypatch.setattr(store, "_write_blob", delayed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(store.put_artifact, spec, b"late bytes", key="upload")
        try:
            assert waiting.wait(15)
            store.delete_run(run.id, key="delete")
            store.process_pending_operations()
        finally:
            proceed.set()
        with pytest.raises(Conflict):
            future.result(timeout=15)
    assert store.get_operation("delete").state == "succeeded"
    assert store.get_operation("upload").state == "failed"


def test_deleting_experiment_cannot_acquire_new_children(store):
    experiment, episode, run = seed(store)
    artifact(store, run)
    store.delete_experiment(experiment.id, key="delete-experiment")
    with pytest.raises(Conflict):
        store.create_episode(Episode(experiment_id=experiment.id, episode_key="late", seed="2"), key="late-episode")
    with pytest.raises(Conflict):
        store.create_run(Run(experiment_id=experiment.id, episode_id=episode.id), key="late-run")
    store.process_pending_operations()
    assert store.get_operation("delete-experiment").state == "succeeded"


def test_metric_identity_can_be_reused_but_not_redefined(store):
    definition = MetricDefinition(namespace="toy", name="score", version="1", code_hash="code", units="points")
    store.register_metric_definition(definition, key="first-registration")
    imported = definition.model_copy(update={"created_at": "2000-01-01T00:00:00+00:00"})
    assert store.register_metric_definition(imported, key="post-import-registration").result["id"] == definition.id
    with pytest.raises(Conflict):
        store.register_metric_definition(definition.model_copy(update={"units": "different"}), key="redefinition")
