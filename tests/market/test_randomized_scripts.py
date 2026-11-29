from random import Random

import pytest

from quorum.core.config import RunConfig
from quorum.core.contracts import AgentView
from quorum.packs.market.agents import MarketPolicy, PriceRandomization, ScriptOptions, price_bounds
from quorum.packs.market.config import MarketModelConfig
from quorum.packs.market.data import private_snapshot, public_snapshot
from quorum.runner import build_engine
from tests.market.test_feeds_agents import config, context


def test_seeded_quotes_both_sides_and_tick_grid():
    engine = build_engine(config())
    view = AgentView(actor_id="A", as_of_time_us=0, public_data=(public_snapshot(engine.state, 0),),
                     private_data=(private_snapshot(engine.state, "A"),))
    for side in ("buy", "sell"):
        policy = MarketPolicy("scripted", ScriptOptions.model_validate({
            "price_randomization": {"enabled": True},
            "orders": [{"decision_index": 0, "symbol": "ACME", "side": side, "quantity": 1, "price": 10000}],
        }), "random-test", MarketModelConfig())
        values = []
        for seed in range(100):
            ctx = context()
            ctx.rng = Random(seed)
            values.append(policy.decide(view, ctx)[0].payload.price)
        assert min(values) < 10000 < max(values)
        assert all(9995 <= value <= 10005 for value in values)
        assert policy.decide(view, context()) == policy.decide(view, context())
        policy.params = policy.params.model_copy(update={"price_randomization": PriceRandomization()})
        assert policy.decide(view, context())[0].payload.price == 10000


@pytest.mark.parametrize("value", [-1, True, 5.5, "5"])
def test_invalid_range(value):
    with pytest.raises(ValueError):
        PriceRandomization(range_minor=value)


def test_tick_bounds_zero_range_and_unrepresentable_band():
    assert price_bounds(10000, 25, 500) == (380, 420)
    assert price_bounds(1, 1, 5) == (1, 6)
    assert price_bounds(10000, 25, 0) == (400, 400)
    raw = config().model_dump()
    raw["scenario_params"]["instruments"][0]["tick_size_minor"] = 100
    raw["actors"][0] = {"actor_id": "A", "policy": "scripted", "params": {
        "price_randomization": {"enabled": True, "range_minor": 0},
        "orders": [{"decision_index": 0, "symbol": "ACME", "side": "buy", "quantity": 1, "price": 9999}]}}
    with pytest.raises(ValueError, match="no valid tick"):
        build_engine(RunConfig.model_validate(raw))
