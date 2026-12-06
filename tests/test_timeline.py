from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.timeline import TimelineService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.queries import EvidenceQuery, ViewRequest
from tests.e2e.test_spaces_e2e import installed_spaces as installed_spaces


@pytest.fixture
def recorded(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        data = load_config(Path("configs/market/market_first_trade_ai.yaml")).model_dump()
        data["scenario_params"]["models"] = {"fake_response": '{"action":"buy","symbol":"ACME","quantity":1,"price":10000}'}
        run = EngineRuns(store).execute(RunConfig.model_validate(data))
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[run["run_id"]]))
        yield TimelineService(InspectionService(explorer)), run["run_id"], view


def test_interaction_groups_only_exact_commit_and_exposes_models(recorded):
    service, run, view = recorded
    events = service.inspector.rows("events", run, view)
    trade = next(e for e in events if e["type"] == "market.trade" and e["sim_time_us"] == 4000000)
    detail = service.interaction(run, trade["id"], view)["data"]
    assert all(e["commit_seq"] == trade["commit_seq"] for e in detail["events"])
    assert detail["event"]["presentation"]["fields"]["Total"] == "$100.00 USD"
    previous = detail["previous_decision"]
    assert previous["sim_time_us"] == 4000000
    decision = service.interaction(run, previous["id"], view)["data"]
    assert len(decision["models"]) == 1
    assert decision["models"][0]["output"]["action"] == "buy"
    assert "Buy exactly one" in decision["models"][0]["prompt"]


def test_state_projection_uses_snapshots_and_pack_facts(recorded):
    service, run, view = recorded
    summary = service.state_summary(run, view)["data"]
    seller_cash = next(f for f in summary["facts"] if f["subject"] == "seller" and f["label"] == "Cash")
    assert (seller_cash["before"], seller_cash["after"], seller_cash["changed"]) == ("$0.00 USD", "$400.00 USD", True)


@pytest.mark.parametrize("method", ["agent_state_history", "state_summary"])
def test_inventory_extraction_uses_bounded_source_budget(recorded, method):
    from quorum.storage.errors import InvalidQuery

    service, run, view = recorded
    read = getattr(service, method)
    expected = read(run, view)["data"]
    source = service.inspector.rows("state", run, view, filters={"kind": "engine_snapshot"})[0]
    service.store.config.query.max_artifact_bytes = 1
    with pytest.raises(InvalidQuery, match="inspection read limit"):
        service.store.read_view_artifact(source["artifact_id"], view)
    assert read(run, view)["data"] == expected
    service.store.config.query.max_series_source_bytes = 1
    with pytest.raises(InvalidQuery, match="series read limit"):
        read(run, view)


def test_agent_inventory_history_uses_delivered_inputs_and_view_cutoff(recorded, monkeypatch):
    service, run, view = recorded
    history = service.agent_state_history(run, view)["data"]
    assert history
    for row in [r for r in history if r["perspective"] == "agent"]:
        assert all(f["subject"] == row["actor_id"] for f in row["facts"])
        assert all(f["observed_at_us"] <= row["time_us"] for f in row["facts"])
        cash = next(f for f in row["facts"] if f["label"] == "Cash")
        assert cash["units"] == "USD cents" and type(cash["number"]) is int
        assert cash["chart_key"] == "market.inventory.cash"
        available = next(f for f in row["facts"] if f["label"] == "Available cash")
        reserved = next(f for f in row["facts"] if f["label"] == "Reserved cash")
        assert available["number"] == cash["number"] - reserved["number"]
        assert available["chart_key"] == "market.inventory.available_cash"
    buyer = [r for r in history if r["actor_id"] == "ai_buyer" and r["perspective"] == "agent"]
    assert buyer
    assert any(f["label"] == "ACME · Settled shares" for f in buyer[-1]["facts"])
    world = [r for r in history if r["actor_id"] == "seller" and r["perspective"] == "researcher"]
    assert [next(f["number"] for f in r["facts"] if f["label"] == "Cash") for r in world] == [0, 40000]
    # An inherited segment must not expose decisions after the branch cutoff.
    cutoff = history[0]["commit_seq"]
    monkeypatch.setattr(service.inspector, "segments", lambda *_: [(run, cutoff)])
    prefix = service.agent_state_history(run, view)["data"]
    assert prefix and all(r["commit_seq"] <= cutoff for r in prefix)


def test_broken_optional_projections_keep_recorded_evidence(recorded, monkeypatch):
    from types import SimpleNamespace
    service, run, view = recorded
    def unsupported(*args):
        raise ValueError("Unsupported recorded version")
    monkeypatch.setattr(service, "plugin", lambda _: SimpleNamespace(
        event_summary=unsupported, state_facts=unsupported))
    decisions = service.inspector.rows("events", run, view, filters={"type": "core.decided"})
    event = next(e for e in decisions if e["sim_time_us"] == 4000000)
    model = service.interaction(run, event["id"], view)["data"]["models"][0]
    assert model["presentation"] is None
    assert model["output"]["action"] == "buy"
    assert "Buy exactly one" in model["prompt"]
    summary = service.state_summary(run, view)["data"]
    assert summary["facts"] == []
    assert "could not interpret" in summary["note"]


def test_timeline_hints_do_not_hide_unknown_events(recorded):
    service, run, view = recorded
    page = service.inspector.timeline(EvidenceQuery(kind="events", run_id=run, view=view, limit=100))["data"]
    trade = next(e for e in page if e["type"] == "market.trade")
    order = next(e for e in page if e["type"] == "market.order" and e["commit_seq"] == trade["commit_seq"])
    assert trade["presentation"]["group"] == order["presentation"]["group"]
    assert trade["presentation"]["category"] == "Trade"
    assert trade["presentation"]["participants"] == ("buyer", "seller") or trade["presentation"]["participants"] == ["buyer", "seller"]


def test_framework_does_not_import_domain_presenters():
    import ast
    for path in [Path("src/quorum/services/timeline.py"), Path("src/quorum/services/presentation.py")]:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not any(isinstance(n, ast.ImportFrom) and (n.module or "").startswith(("quorum.packs", "quorum.experiments")) for n in ast.walk(tree))


def test_activity_filters_before_pagination_and_reports_all_facets(recorded):
    service, run, view = recorded
    query = EvidenceQuery(kind="events", run_id=run, view=view, limit=1)
    first = service.activity(query)
    assert "Trade" in first["page"]["facets"]["category"]
    assert first["page"]["total_events"] > 50
    matches = service.activity(query.model_copy(update={"filters": {"participant": "ai_buyer", "category": "Trade"}}))
    assert matches["page"]["total_matches"] == 1
    assert matches["data"][0]["sim_time_us"] == 4000000
    assert matches["page"]["next_cursor"] is None
    from quorum.storage.errors import InvalidQuery
    with pytest.raises(InvalidQuery):
        service.activity(query.model_copy(update={"cursor": first["page"]["next_cursor"], "filters": {"category": "Trade"}}))


def test_activity_delivery_headlines_use_recorded_sources_and_pack_routine_flag(recorded):
    service, run, view = recorded
    query = EvidenceQuery(kind="events", run_id=run, view=view, limit=100)
    full = service.activity(query.model_copy(update={"filters": {"routine": "true"}}))["data"]
    delivery = next(e for e in full if e["type"] == "core.delivered")
    assert "Market feed updated" in delivery["presentation"]["title"]
    assert "buyer" in delivery["presentation"]["title"]
    assert delivery["presentation"]["routine"]
    default = service.activity(query)["data"]
    assert delivery["id"] not in {e["id"] for e in default}


def test_activity_includes_ancestor_events_only_through_checkpoint(recorded):
    from quorum.storage.models import Checkpoint, Run
    from tests.storage_contract import artifact, commit, seed
    service, _, _ = recorded
    store = service.store
    experiment, episode, parent = seed(store, capabilities_json={"checkpoint": True})
    batch, _ = commit(store, parent)
    manifest = artifact(store, parent, "checkpoint", b'{"schema_version":1,"artifacts":[]}', kind="checkpoint_manifest")
    checkpoint = Checkpoint(run_id=parent.id, commit_seq=1, sim_time_us=1, state_hash=batch.state_hash,
        manifest_artifact_id=manifest.id, capabilities_json={"fork": True})
    store.register_checkpoint(checkpoint, key="checkpoint")
    child = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_child_run(child, checkpoint.id, {}, key="child")
    commit(store, parent, 2)
    view = service.explorer.capture(ViewRequest(run_ids=[child.id]))
    result = service.activity(EvidenceQuery(kind="events", run_id=child.id, view=view))
    assert result["page"]["total_events"] == 1
    assert result["data"][0]["inherited"]


def test_missing_pack_retains_raw_interaction_and_stale_views_fail(recorded, monkeypatch):
    from quorum.storage.errors import Conflict
    from quorum.storage.models import Experiment
    service, run, view = recorded
    monkeypatch.setattr(service, "plugin", lambda _: None)
    assert service.state_summary(run, view)["data"]["facts"] == []
    event = service.inspector.rows("events", run, view)[0]
    assert service.interaction(run, event["id"], view)["data"]["raw_commit"]
    service.store.create_experiment(Experiment(name="concurrent", scenario="other"), key="other")
    with pytest.raises(Conflict):
        service.interaction(run, event["id"], view)


def test_agent_inspection_uses_delivered_view_and_private_facts(recorded):
    from quorum.services.inspection import InspectionRequest
    service, run, view = recorded
    result = service.inspector.inspect(InspectionRequest(run_ids=[run], view=view, time_us=4000000,
        perspective="agent", subject_id="ai_buyer"))["data"][0]
    assert result["presentation"]["fields"]["Cash"] == "$200.00 USD"
    assert "What ai_buyer observed" == result["presentation"]["title"]
    assert "seller" not in str(result["changes"])


def test_publication_and_delivery_are_distinct_and_linked(recorded):
    service, run, view = recorded
    delivered = service.inspector.rows("events", run, view, filters={"type": "core.delivered"})[0]
    detail = service.interaction(run, delivered["id"], view)["data"]
    assert detail["publication"]["type"] == "core.publish"
    assert detail["publication"]["seq"] < delivered["seq"]
    summary = detail["event"]["presentation"]
    assert "Market feed updated" in summary["title"]
    assert summary["fields"]["Recipients"]
    assert summary["sections"] == detail["publication"]["presentation"]["sections"]


def test_receipt_delivery_explains_the_recorded_action(recorded):
    service, run, view = recorded
    deliveries = service.inspector.rows("events", run, view, filters={"type": "core.delivered"})
    details = [service.interaction(run, e["id"], view)["data"] for e in deliveries if e["sim_time_us"] == 4000001]
    receipt = next(d for d in details if "Action accepted confirmation" in d["event"]["presentation"]["title"])
    summary = receipt["event"]["presentation"]
    assert summary["fields"]["Recipients"] == "ai_buyer"
    action = next(s for s in summary["sections"] if s["title"] == "Action acknowledged · Submit order")
    assert action["fields"]["Asset"] == "ACME"
    assert action["fields"]["Shares"] == "1"
    assert action["fields"]["Price"] == "$100.00 USD"


def test_nonmarket_pack_supplies_its_own_facts(recorded):
    service, _, _ = recorded
    run = EngineRuns(service.store).execute(load_config(Path("configs/toy.yaml")))["run_id"]
    view = service.explorer.capture(ViewRequest(run_ids=[run]))
    facts = service.state_summary(run, view)["data"]["facts"]
    assert facts[0] == {"label": "Resource balance", "subject": "A", "before": "5", "after": "3", "changed": True,
                        "changed_at_us": facts[0]["changed_at_us"]}
    assert facts[0]["changed_at_us"] is not None


def test_information_space_projection_uses_configured_membership(installed_spaces):
    from quorum.runner import build_engine
    from quorum.services.presentation import event_summary
    from tests.e2e.test_spaces_e2e import config
    settings = RunConfig.model_validate(config())
    engine = build_engine(settings)
    engine.run()
    summaries = [event_summary({"type": e.kind, "payload_json": {
        "engine_event": engine.registry.codec.encode(e)}}, settings.model_dump())
        for e in engine.events if e.kind == "core.space_projected"]
    private = next(s for s in summaries if s["space"] == "fast")
    shared = next(s for s in summaries if s["space"] == "tape")
    assert private["scope"] == "Private to alice"
    assert shared["participants"] == ("bob", "reader", "rogue")
    assert shared["fields"]["Delivery"] == "Routing/publication is not proof of receipt."


def test_space_inspection_surfaces_access_and_recorded_contents(recorded, installed_spaces):
    from quorum.services.inspection import InspectionRequest
    from tests.e2e.test_spaces_e2e import config
    service, _, _ = recorded
    run = EngineRuns(service.store).execute(RunConfig.model_validate(config()))["run_id"]
    view = service.explorer.capture(ViewRequest(run_ids=[run]))
    world = service.inspector.inspect(InspectionRequest(run_ids=[run], view=view, time_us=20))["data"][0]
    assert world["observation"]["sim_time_us"] <= 20
    assert {s["name"] for s in world["spaces"]} >= {"world", "fast", "tape", "forum"}
    assert any(s["available"] and s["messages"] for s in world["spaces"])
    agent = service.inspector.inspect(InspectionRequest(run_ids=[run], view=view, time_us=20,
        perspective="agent", subject_id="alice"))["data"][0]
    titles = [s["title"] for s in agent["presentation"]["sections"]]
    assert "Information space · fast" in titles
    assert "Information space · forum" in titles
    assert "Information space · tape" not in titles
    routed = service.activity(EvidenceQuery(kind='events', run_id=run, view=view,
        filters={'information_stage': 'routed', 'space': 'tape'}, limit=10))['data']
    assert len(routed) == 1
    flow = service.interaction(run, routed[0]['id'], view)['data']['information_flow']
    assert flow['route']['version'] == 2
    assert flow['before']['space_id'] == 'world'
    assert 'classified' in str(flow['before']['payload'])
    assert 'classified' not in str(flow['after']['payload'])
    assert flow['after']['visible_at'] == 3
    assert flow['original']['space_id'] == 'world'
    assert flow['original']['payload'] == flow['before']['payload']
    assert routed[0]['presentation']['fields']['Transfer'] == 'world → tape'
    assert 'Removed fields: secret' in routed[0]['presentation']['fields']['Transformation']
    digest = service.activity(EvidenceQuery(kind='events', run_id=run, view=view,
        filters={'information_stage': 'routed', 'space': 'digest'}, limit=10))['data'][0]
    chained = service.interaction(run, digest['id'], view)['data']['information_flow']
    assert chained['original']['space_id'] == 'world'
    assert chained['before']['space_id'] == 'tape'
    assert chained['after']['space_id'] == 'digest'
    assert 'classified' in str(chained['original']['payload'])
    assert 'classified' not in str(chained['before']['payload'])
    assert chained['after']['payload'] != chained['before']['payload']
    delivered = service.activity(EvidenceQuery(kind='events', run_id=run, view=view,
        filters={'information_stage': 'delivered', 'space': 'tape'}, limit=10))['data']
    assert delivered
    assert delivered[0]['presentation']['fields']['Transfer'] == 'world → tape'
    assert service.interaction(run, delivered[0]['id'], view)['data']['information_flow'] == flow
    held = service.activity(EvidenceQuery(kind='events', run_id=run, view=view,
        filters={'information_stage': 'issue', 'space': 'held'}, limit=10))['data']
    assert held and all(e['information_stage'] == 'issue' for e in held)


@pytest.mark.parametrize("response,status", [('{"action":"hold"}', "success"), ("invalid JSON", "schema_error")])
def test_recorded_model_hold_and_failure_stay_distinct(tmp_path, response, status):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        data = load_config(Path("configs/market/market_first_trade_ai.yaml")).model_dump()
        data["scenario_params"]["models"] = {"fake_response": response}
        run = EngineRuns(store).execute(RunConfig.model_validate(data))["run_id"]
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[run]))
        service = TimelineService(InspectionService(explorer))
        decisions = service.inspector.rows("events", run, view, filters={"type": "core.decided"})
        detail = service.interaction(run, next(e["id"] for e in decisions if e["sim_time_us"] == 4000000), view)["data"]
        model = detail["models"][0]
        assert model["call"]["status"] == status
        if status == "success":
            assert model["presentation"]["title"] == "Model returned hold"
        else:
            assert model["presentation"] is None
