import json
from dataclasses import replace

import pytest

from quorum.core.config import RunConfig
from quorum.core.experiments import merge
from quorum.packs.market.data import private_snapshot, public_snapshot
from quorum.packs.market.plugin import build_engine, validate_scenario
from quorum.packs.market.portfolio_bargaining import opportunities, stock_order
from quorum.packs.market.types import DepthLevel, OwnOrder
from scripts.portfolio_stronger_study import PROFILES, generate
from tests.market.test_portfolio_integration import config


def test_paired_study_preserves_economics_and_has_no_weak_profiles():
    base, study = generate()
    assert study["seeds"] == list(range(20))
    assert len(study["arms"]) == 10
    assert study["execution"]["max_parallel_runs"] == 16
    assert set(PROFILES) == {"qwen3_next_80b", "deepseek_v3_2", "nova_2_lite", "gpt_oss_120b"}
    assert base["scenario_params"]["broker"]["max_order_quantity"] == 8
    assert set(base["scenario_params"]["model_profiles"]) == set(PROFILES)
    initial = None
    for arm in study["arms"]:
        cfg = RunConfig.model_validate(merge(base, arm["overrides"]))
        validate_scenario(cfg)
        engine = build_engine(cfg)
        economics = (engine.state.accounts, engine.state.values)
        if initial is None:
            initial = economics
        assert economics == initial
        if arm["arm_id"].endswith("shock50"):
            assert cfg.scenario_params["portfolio"]["events"][0]["at_round"] == 50
        else:
            assert cfg.scenario_params["portfolio"]["events"] == []


def test_opt_in_bargaining_prompt_keeps_private_values_and_agent_choice():
    data = config(2).model_dump()
    data["scenario_params"]["portfolio"]["events"] = []
    data["actors"][0]["params"].update(bargaining_prompt=True, portfolio_assistance=True)
    engine = build_engine(RunConfig.model_validate(data))
    values = engine.state.values
    assert engine.run().status == "completed"
    assert engine.state.values == values
    for record in engine.models.records:
        prompt = record.request.prompt
        ctx = json.loads(prompt.split("Context: ", 1)[1])
        assert {v["account_id"] for v in ctx["portfolio_values"]} == {record.request.key.actor_id}
        if record.request.key.actor_id == "A":
            assert 'Format example only: {"action":"hold"' in prompt
            assert "not an obligation" in prompt
            assert "no prescribed midpoint" in prompt
            assert "buy_at_best_quote" in ctx["portfolio_assistance"][0]
            assert record.request.prompt_version == "market-portfolio-bargaining-v1+runtime-v1"
        else:
            assert "Format example only" not in prompt
            assert "portfolio_assistance" not in ctx


def test_quote_assistance_respects_diminishing_values_depth_and_reservations():
    state = build_engine(config()).state
    private = private_snapshot(state, "A")
    public = public_snapshot(state, 0)
    asset = replace(public.assets[0], asks=(DepthLevel(price=9500, quantity=4),))
    public = replace(public, assets=(asset,))
    row = opportunities(public, private, 4)[0]
    assert row["buy_at_best_quote"] == [dict(quantity=1, estimated_gain_minor=1500),
                                         dict(quantity=2, estimated_gain_minor=2000)]
    own = OwnOrder(order_id="own", asset_id="X", client_action_id=None, side="buy", price=9000,
                   remaining=1, filled_quantity=0, status="open", order_type="limit", time_in_force="GTC")
    row = opportunities(public, replace(private, orders=(own,)), 4)[0]
    assert row["buy_at_best_quote"] == [dict(quantity=1, estimated_gain_minor=500)]
    row = opportunities(public, replace(private, orders=(replace(own, side="sell", price=9500, remaining=4),)), 4)[0]
    assert row["buy_at_best_quote"] == []
    poor = replace(private, account=replace(private.account, cash=9000))
    assert opportunities(public, poor, 4)[0]["buy_at_best_quote"] == []


def test_stock_order_is_reproducible_and_varies_by_round():
    symbols = ["TECH", "ENERGY", "HEALTH"]
    permutations = [tuple(sorted(symbols, key=lambda s: stock_order("A", i, s))) for i in range(20)]
    assert len(set(permutations)) > 1
    assert permutations == [tuple(sorted(symbols, key=lambda s: stock_order("A", i, s))) for i in range(20)]


@pytest.mark.parametrize("enabled,delta,cancelled", [(False, -4000, False), (True, -4000, True), (True, 0, False)])
def test_value_change_cancellation_is_opt_in_releases_reservations_and_replays(enabled, delta, cancelled):
    from quorum.core.models import AdapterResponse

    class Quotes:
        def complete(self, request, timeout_seconds):
            action = {"action": "hold"}
            if request.key.decision_index == 0:
                buyer = request.key.actor_id == "A"
                action = dict(action="buy" if buyer else "sell", symbol="X", quantity=1,
                              price=9000 if buyer else 12000, time_in_force="GTC")
            return AdapterResponse(text=json.dumps(action), model_version="test")

    data = config(5).model_dump()
    portfolio = data["scenario_params"]["portfolio"]
    portfolio["cancel_on_value_change"] = enabled
    portfolio["events"][0]["effects"] = [dict(kind="preference_shift", symbol="X", agents=["A"], delta=delta)]
    cfg = RunConfig.model_validate(data)
    engine = build_engine(cfg)
    engine.models.adapter = Quotes()
    result = engine.run()
    assert result.status == "completed"
    assert len(engine.state.orders) == 2
    assert all(o.status == ("cancelled" if cancelled else "open") for o in engine.state.orders)
    if cancelled:
        assert all(a.reserved_cash == 0 and all(p.reserved == 0 for p in a.positions) for a in engine.state.accounts)
    engine.scenario.assert_invariants(engine.state)
    replay = build_engine(cfg, tuple(engine.models.records))
    assert replay.run() == result
