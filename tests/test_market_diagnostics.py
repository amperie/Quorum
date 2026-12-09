import json
from time import perf_counter

import pytest

from quorum.core.experiments import ArmSpec
from quorum.packs.market.allocation_diagnostics import NAME
from quorum.packs.market.config import MarketModelConfig
from quorum.services.backfill_diagnostics import backfill
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.explorer import ExplorerService
from quorum.services.market_diagnostics import MarketDiagnostics
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import InvalidQuery
from quorum.storage.queries import ViewRequest
from tests.market.test_portfolio_integration import TradingAdapter, config


def test_agent_series_backfill_preserves_existing_results(tmp_path, monkeypatch):
    from quorum.packs.market import agent_metrics
    from quorum.services.inspection import InspectionService
    from quorum.storage.models import Owner

    monkeypatch.setattr(MarketModelConfig, 'adapter', lambda self: TradingAdapter())
    with create_backend(StorageConfig(file={'root':tmp_path/'legacy'})) as store:
        with monkeypatch.context() as old_pack:
            old_pack.setattr(agent_metrics, 'artifacts', lambda *args: {})
            result = EngineExperiments(store).execute(config(), [0], arms=[ArmSpec(arm_id='portfolio')])
        run_id = result['runs'][0]['run_id']
        original = store.get_run(run_id)
        owner = Owner(kind='run', id=run_id)
        old = {a.logical_name:a.id for a in store.list_artifacts(owner)}
        explorer = ExplorerService(store)
        inspector = InspectionService(explorer)
        key = 'market.agent.economic_gain:A'
        view = explorer.capture(ViewRequest(run_ids=[run_id]))
        assert inspector.series(run_id, view, key)['data']['availability'] == 'unavailable'
        def forbidden(*args, **kwargs):
            raise AssertionError('Backfill must not call a model')
        monkeypatch.setattr(TradingAdapter, 'complete', forbidden)
        assert backfill(store, run_id)['status'] == 'ready'
        assert backfill(store, run_id)['status'] == 'already_available'
        assert store.get_run(run_id) == original
        published = {a.logical_name:a.id for a in store.list_artifacts(owner)}
        assert all(published[name] == identity for name, identity in old.items())
        view = explorer.capture(ViewRequest(run_ids=[run_id]))
        curves = [inspector.series(run_id, view, f'market.agent.economic_gain:{a}')['data'] for a in ('A','B')]
        assert sum(c['points'][-1]['value'] for c in curves) == 13000


@pytest.fixture
def recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(MarketModelConfig, "adapter", lambda self: TradingAdapter())
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        started = perf_counter()
        result = EngineExperiments(store).execute(
            config(), [0, 1], arms=[ArmSpec(arm_id="portfolio")]
        )
        assert result["status"] == "completed"
        print(f"Two-run recording with diagnostics: {perf_counter() - started:.3f}s")
        explorer = ExplorerService(store)
        yield store, result, explorer


def test_api_bounded_reads_and_aggregation(recorded, monkeypatch):
    store, result, explorer = recorded
    svc = MarketDiagnostics(explorer)
    run_id = result["runs"][0]["run_id"]
    view = explorer.capture(ViewRequest(run_ids=[run_id]))
    original = store.query_evidence
    queries = []

    def bounded(query):
        queries.append(query)
        assert query.kind == "artifacts" and "logical_name" in query.filters
        return original(query)

    monkeypatch.setattr(store, "query_evidence", bounded)
    started = perf_counter()
    data = svc.read(run_id, view)["data"]
    elapsed = perf_counter() - started
    print(
        f"Summary: {elapsed:.3f}s, {len(json.dumps(data))} bytes, {len(queries)} indexed artifact query"
    )
    assert len(queries) == 1
    assert data["efficiency_percent"] == 81.25
    assert len(json.dumps(data)) < 20000
    assert data["time_binned"] and len(data["cells"]) == data["cell_count"] == 10
    holdings = svc.read(run_id, view, section="holdings", period=1, symbol="X")["data"]["rows"]
    assert {r["agent"]: r["actual"] for r in holdings} == {"A": 3, "B": 1}
    assert svc.read(run_id, view, section="events", period=0, symbol="X", kind="execution")["data"]["rows"] == []
    window = svc.read(run_id, view, section="events", period=1, symbol="X", kind="execution")["data"]["rows"]
    assert window and all(60 <= row["time_us"] < 120 for row in window)
    events = svc.read(run_id, view, section="events", agent="A", kind="decision")["data"]["rows"]
    assert events and all(r["agent"] == "A" and r["kind"] == "decision" for r in events)
    assert all(store.read_view_artifact(r["source_artifact_id"], view) for r in events)
    with pytest.raises(InvalidQuery):
        svc.read(run_id, view, section="holdings", period=100, symbol="X")
    assert svc.read(run_id, view, section="events", offset=100)["data"]["rows"] == []
    experiment = svc.experiment(result["experiment_id"])["data"]
    assert experiment["ready"] == 2 and experiment["cells"][0]["efficiency_percent"] == 100
    assert experiment["cells"][0]["runs"] == 2
    assert backfill(store, run_id)["status"] == "already_available"
    monkeypatch.setattr(store, "query_evidence", original)
    from quorum.services.inspection import InspectionService
    inspector = InspectionService(explorer)
    catalog = inspector.descriptors(run_id, view)['data']['series']
    grouped = [d for d in catalog if d.get('comparison_group') == 'market.agent.economic_gain']
    assert {d['participant'] for d in grouped} == {'A', 'B'}
    curves = [inspector.series(run_id, view, d['key'])['data'] for d in grouped]
    assert all(c['availability'] == 'available' for c in curves)
    assert sum(c['points'][-1]['value'] for c in curves) == 13000
    key = grouped[0]['key']
    exact = inspector.series(run_id, view, key, start_us=600, end_us=600, exact=True)['data']
    assert len(exact['points']) == 1 and exact['points'][0]['time_us'] == 600
    legacy = dict(svc.summary(run_id, view), version=1)
    del legacy["time_cells"]
    artifact = svc.artifact
    monkeypatch.setattr(svc, "artifact", lambda run, boundary, name:
                        None if name == NAME else legacy if name == "market.diagnostics.v1.json"
                        else artifact(run, boundary, name))
    old = svc.read(run_id, view)["data"]
    assert not old["time_binned"] and len(old["cells"]) == 2
    assert old["efficiency_percent"] == data["efficiency_percent"]


def test_backfill_without_live_calls(recorded, monkeypatch):
    store, result, explorer = recorded
    run_id = result["runs"][0]["run_id"]
    # Remove only the derived manifest to simulate an interrupted backfill.
    with store._transaction(write=True) as state:
        for key, row in list(state["artifacts"].items()):
            if row["owner"]["id"] == run_id and row["logical_name"] == NAME:
                del state["artifacts"][key]

    def forbidden(*args, **kwargs):
        raise AssertionError("No live model calls during backfill")

    monkeypatch.setattr(TradingAdapter, "complete", forbidden)
    assert backfill(store, run_id)["status"] == "ready"
    assert backfill(store, run_id)["status"] == "already_available"
    view = explorer.capture(ViewRequest(run_ids=[run_id]))
    assert MarketDiagnostics(explorer).read(run_id, view)["data"]["efficiency_percent"] == 81.25
