from dataclasses import replace
from random import Random

from quorum.core.config import RunConfig
from quorum.core.experiments import merge
from quorum.packs.market.data import private_snapshot, public_snapshot
from quorum.packs.market.plugin import build_engine, validate_scenario
from quorum.packs.market.portfolio_simple import decisions
from quorum.packs.market.types import DepthLevel
from scripts.portfolio_simple_study import generate
from tests.market.test_portfolio_integration import config


def test_simple_takes_profitable_size_and_respects_cash():
    state = build_engine(config()).state
    public, private = public_snapshot(state, 0), private_snapshot(state, "A")
    public = replace(public, assets=(replace(public.assets[0], asks=(DepthLevel(price=9500, quantity=4),)),))
    action, = decisions(public, private, 3, 1, Random(1))
    assert (action.side, action.quantity, action.price, action.time_in_force) == ("buy", 2, 9500, "IOC")
    poor = replace(private, account=replace(private.account, cash=9500))
    action, = decisions(public, poor, 3, 1, Random(1))
    assert action.quantity == 1


def test_simple_posts_midpoint_without_a_quote():
    state = build_engine(config()).state
    action, = decisions(public_snapshot(state, 0), private_snapshot(state, "A"), 1, 1, Random(1))
    assert (action.side, action.price, action.quantity) == ("buy", 10500, 1)


def test_replication_arms_validate_and_preserve_starting_economics():
    base, study = generate()
    assert len(study["arms"]) == 8 and len(study["seeds"]) == 20
    for arm in study["arms"]:
        cfg = RunConfig.model_validate(merge(base, arm["overrides"]))
        validate_scenario(cfg)
        assert not cfg.scenario_params["model_profiles"]
        assert not cfg.scenario_params["models"]["live"]
        assert cfg.scenario_params["accounts"] == base["scenario_params"]["accounts"]
        assert cfg.scenario_params["portfolio"]["values"] == base["scenario_params"]["portfolio"]["values"]


def test_real_engine_multiaction_replays_without_calls_and_conserves_resources():
    base, study = generate()
    arm = next(a for a in study["arms"] if a["arm_id"] == "large_three_actions")
    data = merge(base, arm["overrides"])
    data["engine"]["end_time_us"] = 6_000_000
    data["scenario_params"]["portfolio"]["events"] = []
    cfg = RunConfig.model_validate(data)
    engine = build_engine(cfg)
    result = engine.run()
    assert result.status == "completed", result.error
    engine.scenario.assert_invariants(engine.state)
    assert engine.state.trades
    assert not engine.models or not engine.models.records
    assert not [c for c in engine.commits if c.outcome.reason_code in {
        "insufficient_cash", "insufficient_shares", "portfolio_position_limit", "self_trade_prevented"}]
    replay = build_engine(cfg)
    assert replay.run() == result
    assert replay.state == engine.state
