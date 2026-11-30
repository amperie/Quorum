import json
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import DiffRequest, InspectionRequest, InspectionService, semantic
from quorum.storage.errors import Conflict, IntegrityError, InvalidQuery
from quorum.storage.models import Checkpoint, MetricDefinition, MetricResult, Run, StateRecord
from quorum.storage.queries import EvidenceQuery, ViewRequest
from tests import test_explorer_storage
from tests.storage_contract import artifact, commit, seed

explorer_store = test_explorer_storage.explorer_store


def test_comparison_normalizes_only_registered_trace_identity():
    assert semantic({"type": {"label": "custom"}}) == {"type": {"label": "custom"}}
    assert semantic({"event_id": "meaningful-a"}) != semantic({"event_id": "meaningful-b"})
    a = {"type": "quorum.core.contracts.EventEnvelope", "fields": {"event_id": "a", "payload": {"value": 1}}}
    b = {"type": a["type"], "fields": {"event_id": "b", "payload": {"value": 1}}}
    assert semantic(a) == semantic(b)


def service(store, ids):
    explorer = ExplorerService(store)
    return InspectionService(explorer), explorer.capture(ViewRequest(run_ids=ids))


def test_inherited_timeline_pages_clip_parent_suffix(explorer_store):
    store = explorer_store
    experiment, episode, parent = seed(store, capabilities_json={"checkpoint": True})
    batch, _ = commit(store, parent)
    manifest = artifact(store, parent, "checkpoint", b'{"schema_version":1,"artifacts":[]}', kind="checkpoint_manifest")
    checkpoint = Checkpoint(run_id=parent.id, commit_seq=1, sim_time_us=1, state_hash=batch.state_hash,
                            manifest_artifact_id=manifest.id, capabilities_json={"fork": True})
    store.register_checkpoint(checkpoint, key="checkpoint")
    child = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_child_run(child, checkpoint.id, {}, key="child")
    commit(store, parent, 2)
    snapshot = artifact(store, parent, "world.json", b'{"balance":5}')
    for seq in (1, 2):
        store.record_state(StateRecord(run_id=parent.id, commit_seq=seq, sim_time_us=seq,
            kind="json", artifact_id=snapshot.id), key=f"world-{seq}")
    inspector, view = service(store, [child.id])
    from quorum.services.timeline import TimelineService
    markers = TimelineService(inspector).snapshots(child.id, view)
    assert len(markers) == 1 and markers[0]["run_id"] == parent.id and markers[0]["commit_seq"] == 1
    query = EvidenceQuery(kind="events", run_id=child.id, view=view, limit=1)
    first = inspector.timeline(query)
    assert len(first["data"]) == 1 and first["data"][0]["inherited"]
    assert first["data"][0]["commit_seq"] == 1
    following = inspector.timeline(query.model_copy(update={"cursor": first["page"]["next_cursor"]}))
    assert following["data"] == [] and not following["page"]["has_more"]
    with pytest.raises(InvalidQuery):
        inspector.timeline(query.model_copy(update={"cursor": "broken"}))


def test_state_never_reads_future_and_reports_actual_boundary(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    commit(store, run)
    commit(store, run, 2)
    output = artifact(store, run, "state.json", b'{"balance":5}')
    store.record_state(StateRecord(run_id=run.id, commit_seq=2, sim_time_us=2, kind="json", artifact_id=output.id), key="state")
    inspector, view = service(store, [run.id])
    request = InspectionRequest(run_ids=[run.id], view=view, time_us=1)
    assert inspector.inspect(request)["data"][0]["availability"] == "unavailable"
    request.time_us = 3
    row = inspector.inspect(request)["data"][0]
    assert row["state"] == {"balance": 5} and row["observation"]["sim_time_us"] == 2
    request.perspective, request.subject_id = "agent", "not-recorded"
    row = inspector.inspect(request)["data"][0]
    assert row["state"] is None and row["models"] == []
    commit(store, run, 3)
    with pytest.raises(Conflict):
        inspector.inspect(request)


def test_real_engine_agent_views_and_descriptive_comparison(explorer_store):
    manifest = EngineExperiments(explorer_store).execute(load_config(Path("configs/toy.yaml")), [0])
    ids = [r["run_id"] for r in manifest["runs"]]
    inspector, view = service(explorer_store, ids)
    rows = inspector.inspect(InspectionRequest(run_ids=ids, view=view, time_us=100000000, perspective="agent", subject_id="A"))["data"]
    assert all(r["availability"] == "available" for r in rows)
    assert all(r["state"]["fields"]["actor_id"] == "A" and not r["models"] for r in rows)
    diff = inspector.diff(DiffRequest(baseline_id=ids[0], treatment_id=ids[1], view=view))["data"]
    assert diff["first_divergence"] is not None
    assert diff["metrics"] and diff["warnings"] == []
    assert all(m["difference"] == 0 for m in diff["metrics"] if m["metric_key"] in {"balance_a", "balance_b"})
    with pytest.raises(InvalidQuery):
        inspector.diff(DiffRequest(baseline_id=ids[0], treatment_id=ids[0], view=view))


def test_agent_view_prefers_later_commit_at_same_time(explorer_store):
    from quorum.storage.models import CommitBatch, Event
    store = explorer_store
    _, _, run = seed(store)
    old = {"fields": {"actor_id": "A", "value": "old"}}
    new = {"fields": {"actor_id": "A", "value": "new"}}
    for seq in (1, 2):
        current = store.get_run(run.id)
        store.commit_transition(CommitBatch(run_id=run.id, seq=seq,
            previous_hash=current["last_commit_hash"], expected_revision=current["revision"],
            sim_time_us=1, state_hash=f"state-{seq}", events=[Event(sim_time_us=1,
                type="core.decided", payload_json={"engine_event": {"fields": {"payload": {
                    "fields": {"views": {"tuple": [old]}}}}}})] if seq == 1 else []), key=f"same-time-{seq}")
    output = artifact(store, run, "view.json", json.dumps(new).encode())
    store.record_state(StateRecord(run_id=run.id, commit_seq=2, sim_time_us=1,
        kind="agent_view", subject_id="A", artifact_id=output.id), key="new-view")
    inspector, view = service(store, [run.id])
    row = inspector.inspect(InspectionRequest(run_ids=[run.id], view=view,
        time_us=1, perspective="agent", subject_id="A"))["data"][0]
    assert row["state"] == new
    assert row["observation"]["commit_seq"] == 2


def test_world_snapshot_is_not_replaced_by_agent_observations(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    commit(store, run)
    commit(store, run, 2)
    world = artifact(store, run, "world.json", b'{"balance":5}')
    agent = artifact(store, run, "agent.json", b'{"balance":99}')
    store.record_state(StateRecord(run_id=run.id, commit_seq=1, sim_time_us=1,
        kind="json", artifact_id=world.id), key="world")
    store.record_state(StateRecord(run_id=run.id, commit_seq=2, sim_time_us=2,
        kind="agent_view", subject_id="A", artifact_id=agent.id), key="agent")
    inspector, view = service(store, [run.id])
    row = inspector.inspect(InspectionRequest(run_ids=[run.id], view=view, time_us=2))["data"][0]
    assert row["state"] == {"balance": 5}
    assert row["observation"]["commit_seq"] == 1
    from quorum.services.timeline import TimelineService
    markers = TimelineService(inspector).snapshots(run.id, view)
    assert len(markers) == 1 and markers[0]["commit_seq"] == 1


def test_bound_series_exact_values_and_sampling(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    commit(store, run)
    points = [{"time_us": i, "value": i * 2} for i in range(10)]
    output = artifact(store, run, "series.json", json.dumps({"codec": "quorum.metric-series.v1", "points": points}).encode())
    huge = artifact(store, run, "huge.json", json.dumps({"codec": "quorum.metric-series.v1", "points": [{"time_us": 1, "value": 10**400}]}).encode())
    definition = MetricDefinition(namespace="test", name="price", version="1", code_hash="x", units="cents")
    store.register_metric_definition(definition, key="definition")
    current = store.get_run(run.id)
    store.finalize_run(run.id, "completed", expected_revision=current["revision"],
        metrics=[MetricResult(run_id=run.id, definition_id=definition.id, metric_key="price", value_json=18,
                              source_commit_seq=1, series_artifact_id=output.id),
                 MetricResult(run_id=run.id, definition_id=definition.id, metric_key="huge", value_json=10**400,
                              source_commit_seq=1, series_artifact_id=huge.id)], key="final")
    inspector, view = service(store, [run.id])
    sampled = inspector.series(run.id, view, "price", points=3)["data"]
    assert sampled["original_count"] == 10 and sampled["points"] == [points[i] for i in [0, 4, 9]]
    exact = inspector.series(run.id, view, "price", start_us=4, end_us=4, exact=True)["data"]
    assert exact["points"] == [points[4]]
    with pytest.raises(InvalidQuery):
        inspector.series(run.id, view, "price", points=3, exact=True)
    assert inspector.series(run.id, view, "absent")["data"]["availability"] == "unavailable"
    assert inspector.series(run.id, view, "huge")["data"]["points"][0]["value"] == 10**400


def test_malformed_json_is_not_missingness(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    outputs = [artifact(store, run, f"bad-{index}.json", content) for index, content in enumerate(
        [b"not-json", b'{"value":1,"value":2}', b'{"value":1e400}'])]
    inspector, view = service(store, [run.id])
    for output in outputs:
        with pytest.raises(IntegrityError):
            inspector.json_artifact(output.id, view)


def test_http_inspection_validates_perspective_and_read_view(explorer_store):
    from fastapi.testclient import TestClient

    from quorum.web.app import create_app
    from tests.test_explorer_http import TOKEN

    _, _, run = seed(explorer_store)
    commit(explorer_store, run)
    inspector, view = service(explorer_store, [run.id])
    with TestClient(create_app(inspector.explorer, TOKEN), base_url="http://127.0.0.1") as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        request = {"run_ids": [run.id], "view": view.model_dump(), "time_us": "0"}
        response = client.post("/api/v1/inspection", json=request)
        assert response.status_code == 200 and response.json()["data"][0]["availability"] == "unavailable"
        assert client.post("/api/v1/inspection", json={**request, "perspective": "agent"}).status_code == 400
        assert client.post("/api/v1/inspection", json={**request, "role": "admin"}).status_code == 400
        assert client.post("/api/v1/inspection", json=request, headers={"Authorization": "Bearer wrong"}).status_code == 401
        paths = client.get("/openapi.json").json()["paths"]
        assert "/api/v1/comparisons/diff" in paths and "/api/v1/runs/{run_id}/metric-series" in paths


def test_identical_events_unmatched_suffix_and_incompatible_runs(explorer_store):
    from quorum.storage.models import CommitBatch, Event

    store = explorer_store
    experiment, episode, a = seed(store)
    b = Run(experiment_id=experiment.id, episode_id=episode.id, horizon=5)
    store.create_run(b, key="b")
    for run in (a, b):
        store.commit_transition(CommitBatch(run_id=run.id, seq=1, expected_revision=1,
            sim_time_us=1, state_hash="same", events=[Event(sim_time_us=1, type="same", payload_json={"value": 1})]), key=run.id)
    inspector, view = service(store, [a.id, b.id])
    request = DiffRequest(baseline_id=a.id, treatment_id=b.id, view=view)
    result = inspector.diff(request)["data"]
    assert result["first_divergence"] is None and "Different horizon" in result["warnings"]
    commit(store, b, 2)
    inspector, request.view = service(store, [a.id, b.id])
    result = inspector.diff(request)["data"]
    assert result["first_divergence"]["unmatched"] and result["first_divergence"]["sim_time_us"] == 2
    inspector.limits["max_event_range"] = 1
    with pytest.raises(InvalidQuery):
        inspector.diff(request)


def test_registered_market_samples_are_source_backed(explorer_store, monkeypatch):
    store = explorer_store
    _, _, run = seed(store, experiment_scenario="market", config_json={"scenario": "market",
        "scenario_params": {"instruments": [{"symbol": "ABC", "currency": "USD"}]}})
    commit(store, run)
    sample = {"type": "quorum.packs.market.types.PriceSample", "version": 1,
              "fields": {"time_us": 1, "symbol": "ABC", "price": 105, "volume": 3}}
    content = {"fields": {"state": {"type": "quorum.packs.market.types.MarketState", "version": 1,
                                   "fields": {"samples": {"tuple": [sample]}}}}}
    output = artifact(store, run, "state.json", json.dumps(content).encode())
    store.record_state(StateRecord(run_id=run.id, commit_seq=1, sim_time_us=1,
                                   kind="engine_snapshot", artifact_id=output.id), key="state")
    inspector, view = service(store, [run.id])
    with monkeypatch.context() as patch:
        patch.setattr(store, "read_view_artifact", lambda *args: pytest.fail("Chart menu must not load snapshots"))
        assert inspector.descriptors(run.id, view)["data"]["series"][0]["key"] == "market.price:ABC"
    result = inspector.series(run.id, view, "market.price:ABC", exact=True)["data"]
    assert result["points"] == [{"time_us": 1, "value": 105}]
    assert result["metric"]["artifact_id"] == output.id
