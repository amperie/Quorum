from pathlib import Path

from quorum.core.config import RunConfig, load_config
from quorum.runner import build_engine


def test_scale_profile_rounds_agents_supply_and_order_schedule():
    config = load_config(Path("configs/market/market_scale_10x100.yaml"))
    assert len(config.actors) == 10
    assert config.engine.end_time_us // config.engine.decision_interval_us == 100
    assert config.engine.model_budget.max_calls == 0
    params = config.scenario_params
    for asset in params["instruments"]:
        assert sum(a["positions"][asset["symbol"]] for a in params["accounts"]) == asset["issued_shares"]
    orders = [o for a in config.actors for o in a.params.get("orders", [])]
    assert len(orders) == 160 and max(o["decision_index"] for o in orders) == 97
    assert {o["symbol"] for o in orders} == {"ACME", "BETA", "GAMMA"}


def test_scale_profile_short_mechanics_sweep():
    data = load_config(Path("configs/market/market_scale_10x100.yaml")).model_dump()
    data["engine"]["end_time_us"] = 10000000
    engine = build_engine(RunConfig.model_validate(data))
    assert engine.run().status == "completed"
    assert sum(e.kind == "core.decided" for e in engine.events) == 10
    assert len(engine.state.trades) == 8
    assert {t.symbol for t in engine.state.trades} == {"ACME", "BETA", "GAMMA"}
    assert sum(a.cash for a in engine.state.accounts) == 100000000
    engine.scenario.assert_invariants(engine.state)
