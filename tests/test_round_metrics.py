from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.core.metrics import RoundMetric, RoundMetrics
from quorum.packs.toy_transfer.plugin import ToyPlugin
from quorum.runner import build_engine


def sample(**updates):
    return RoundMetric(**{"key": "custom", "label": "Custom measurement", "units": "units",
                          "description": "Pack-owned benchmark", "explanation": "Measured before actions",
                          "value": 2, "expected_low": 0, "expected_high": 1, **updates})


@pytest.mark.parametrize("updates", [{"value": float("nan")}, {"expected_low": 2},
    {"expected_high": None}, {"value": None}, {"missing_reason": "missing"}, {"key": ""}, {"value": True}])
def test_round_metric_contract_rejects_invalid_measurements(updates):
    with pytest.raises((TypeError, ValueError)):
        sample(**updates)


def test_round_metric_missingness_and_unique_keys():
    assert sample(value=None, missing_reason="No observation").value is None
    with pytest.raises(ValueError):
        RoundMetrics(round_index=0, samples=(sample(), sample()))


def test_round_hook_records_in_same_commit_as_decision_and_is_deterministic(monkeypatch):
    monkeypatch.setattr(ToyPlugin, "round_metrics", lambda self, state, views, time, index, config: (sample(),))
    config = load_config(Path("configs/toy.yaml"))
    engines = [build_engine(config), build_engine(config)]
    for engine in engines:
        engine.run()
        for commit in engine.commits:
            metrics = [e for e in commit.events if e.kind == "core.round_metrics"]
            decisions = [e for e in commit.events if e.kind == "core.decided"]
            assert bool(metrics) == bool(decisions)
            if metrics:
                assert metrics[0].time_us == decisions[0].time_us
                assert metrics[0].payload.samples[0].value == 2
    assert engines[0].registry.codec.dumps(engines[0].events) == engines[1].registry.codec.dumps(engines[1].events)


def test_invalid_hook_does_not_commit_partial_decision(monkeypatch):
    monkeypatch.setattr(ToyPlugin, "round_metrics", lambda *args: (sample(), sample()))
    engine = build_engine(load_config(Path("configs/toy.yaml")))
    assert engine.run().status == "failed"
    assert not any(e.kind == "core.decided" for e in engine.events)


@pytest.fixture
def recorded_rounds(tmp_path, monkeypatch):
    from quorum.services.engine_runs import EngineRuns
    from quorum.services.explorer import ExplorerService
    from quorum.services.inspection import InspectionService
    from quorum.storage import StorageConfig, create_backend
    from quorum.storage.queries import ViewRequest
    monkeypatch.setattr(ToyPlugin, "round_metrics", lambda self, state, views, time, index, config:
                        (sample(value=None, missing_reason="No reading") if index == 1 else sample(value=index),))
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        result = EngineRuns(store).execute(load_config(Path("configs/toy.yaml")))
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[result["run_id"]]))
        yield InspectionService(explorer), result, view


def test_persisted_metrics_have_expected_bounds_missingness_and_clickable_evidence(recorded_rounds, monkeypatch):
    service, run, view = recorded_rounds
    monkeypatch.setattr(ToyPlugin, "round_metrics", lambda *args: pytest.fail("Analysis must not execute measurements"))
    result = service.series(run["run_id"], view, "custom")["data"]
    assert result["codec"] == "quorum.metric-series.v2"
    assert [p["status"] for p in result["points"]] == ["within", "missing", "outside"]
    assert result["points"][1]["value"] is None
    for point in result["points"]:
        evidence = service.explorer.exact("events", point["source_run_id"], point["event_id"], view)["data"]
        assert evidence["type"] == "core.round_metrics"
        assert evidence["sim_time_us"] == point["time_us"]
    assert any(d["key"] == "custom" for d in service.descriptors(run["run_id"], view)["data"]["series"])


def test_metric_point_budget_never_silently_drops_missing_or_deviations(recorded_rounds):
    from quorum.storage.errors import InvalidQuery
    service, run, view = recorded_rounds
    with pytest.raises(InvalidQuery):
        service.series(run["run_id"], view, "custom", points=2)
    exact = service.series(run["run_id"], view, "custom", start_us=10, end_us=10, exact=True)["data"]
    assert len(exact["points"]) == 1 and exact["points"][0]["missing_reason"] == "No reading"


def test_round_metrics_replay_exactly(recorded_rounds):
    from quorum.services.engine_replay import EngineReplay
    service, original, _ = recorded_rounds
    replay = EngineReplay(service.store).replay(original["run_id"])
    assert replay["replay_verified"] and replay["final_hash"] == original["final_hash"]


def test_market_round_metrics_use_only_received_observations():
    from quorum.core.contracts import AgentView
    from quorum.packs.market.plugin import MarketPlugin
    from quorum.packs.market.types import PublicSnapshot
    config = load_config(Path("configs/market/market_first_trade.yaml"))
    state = build_engine(config).state
    snapshot = PublicSnapshot(time_us=0, assets=(), trades=(), samples=(), announcements=())
    views = (AgentView(actor_id="stale", as_of_time_us=10_000_000, public_data=(snapshot,)),
             AgentView(actor_id="missing", as_of_time_us=10_000_000))
    stale, missing = MarketPlugin().round_metrics(state, views, 10_000_000, 0, config)
    assert stale.value == 10 and stale.expected_high < stale.value
    assert missing.value is None and missing.missing_reason


def test_chart_requests_share_measurements_without_sharing_mutable_results(recorded_rounds, monkeypatch):
    service, run, view = recorded_rounds
    original = service._round_series
    builds = []
    def build(*args):
        builds.append(args)
        return original(*args)
    monkeypatch.setattr(service, "_round_series", build)
    first = service.round_series(run["run_id"], view)
    first["custom"]["points"][0]["value"] = 999
    service.descriptors(run["run_id"], view)
    assert service.series(run["run_id"], view, "custom")["data"]["points"][0]["value"] == 0
    assert len(builds) == 1
    from quorum.storage.errors import InvalidQuery
    service.limits["max_event_range"] = 1
    with pytest.raises(InvalidQuery):
        service.round_series(run["run_id"], view)
    service.limits["max_event_range"] = 1000
    # A cache hit still validates the pinned view and access boundary.
    from quorum.storage.errors import NotFound
    monkeypatch.setattr(service.store, "get_view_runs", lambda _: (_ for _ in ()).throw(NotFound("removed")))
    with pytest.raises(NotFound):
        service.round_series(run["run_id"], view)
