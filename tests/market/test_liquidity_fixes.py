import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from quorum.config_cli import ExperimentConfig
from quorum.core.config import RunConfig, load_config
from quorum.core.experiments import merge
from quorum.packs.market.data import private_snapshot, public_snapshot
from quorum.packs.market.plugin import MarketPlugin, build_engine, validate_scenario
from quorum.packs.market.portfolio import measures
from quorum.packs.market.portfolio_advice import summarize
from quorum.packs.market.types import OwnOrder, Replace
from tests.market.test_matching import engine as matching_engine
from tests.market.test_matching import run, schedule, submit
from tests.market.test_portfolio_integration import config


def test_submission_bounds_reject_without_halting_or_losing_existing_order():
    e = matching_engine()
    e.state = replace(e.state, setup=replace(e.state.setup, reject_outside_collar=True))
    sell = submit(e, "A", "sell", 2, 10000)
    schedule(e, "A", Replace(order_id=sell.command_id, quantity=2, price=13000))
    submit(e, "B", "buy", 1, 13000)
    submit(e, "C", "buy", 1, 10000)
    state = run(e)
    assert len(state.trades) == 1 and state.trades[0].price == 10000
    assert state.statuses[0].phase == "continuous"
    assert sum(c.outcome.reason_code == "price_outside_collar" for c in e.commits) == 2
    assert state.orders[0].remaining == 1


def test_portfolio_prompt_has_round_units_and_no_legacy_schedule_text():
    data = config().model_dump()
    data["scenario_params"]["portfolio"]["order_lifetime_rounds"] = 5
    e = build_engine(RunConfig.model_validate(data))
    assert e.run().status == "completed"
    for record in e.models.records:
        prompt = record.request.prompt
        context = json.loads(prompt.split("Context: ")[1])
        assert "do not invent one" not in prompt
        assert "private_schedules" not in context and "roles" not in context
        assert context["exchange_rules"]["order_lifetime_rounds"] == 5
        assert context["exchange_rules"]["order_lifetime_us"] == 500


def test_conditional_values_distinguish_open_orders_from_holdings():
    state = build_engine(config()).state
    private = private_snapshot(state, "A")
    order = OwnOrder(order_id="buy", asset_id="X", client_action_id=None, side="buy", price=9000,
                     remaining=1, filled_quantity=0, status="open", order_type="limit", time_in_force="GTC")
    row = summarize(public_snapshot(state, 0), replace(private, orders=(order,)), 2)[0]
    assert row["next_buy_value_minor"] == 11000
    assert row["next_buy_value_after_open_buys_minor"] == 10000
    assert row["buy_values_after_open_buys_minor"] == [10000]
    assert row["buy_capacity"] == 1


def liquidity_configs():
    root = Path("configs/market")
    study = ExperimentConfig.model_validate(yaml.safe_load((root/"market_portfolio_liquidity_comparison.yaml").read_text(encoding="utf-8")))
    base = load_config(root/study.base_config).model_dump()
    return [RunConfig.model_validate(merge(base, arm.overrides)) for arm in study.arms]


def test_liquidity_arms_have_identical_economics_and_bounded_dealer():
    control, active = liquidity_configs()
    for cfg in (control, active):
        validate_scenario(cfg)
        assert len(cfg.actors) == 11
        assert cfg.scenario_params["portfolio"]["events"] == []
    assert control.scenario_params == active.scenario_params
    first, second = (build_engine(c) for c in (control, active))
    assert first.state == second.state
    assert measures(first.state) == measures(second.state)
    assert active.actors[-1].params["max_inventory"] == 8


def test_bounded_maker_trades_conserves_resources_and_replays():
    cfg = liquidity_configs()[1].model_dump()
    cfg["engine"].update(end_time_us=6000000)
    for actor in cfg["actors"][:-1]:
        actor.update(policy="portfolio", params={"quantity": 3})
    e = build_engine(RunConfig.model_validate(cfg))
    result = e.run()
    assert result.status == "completed", result.error
    e.scenario.assert_invariants(e.state)
    dealer = next(a for a in e.state.accounts if a.account_id == "liquidity_provider")
    assert dealer.cash >= 0 and all(0 <= p.economic_quantity <= 8 for p in dealer.positions)
    assert any("liquidity_provider" in (t.buyer, t.seller) for t in e.state.trades)
    assert not any(c.outcome.reason_code in {"portfolio_position_limit", "insufficient_cash", "price_outside_collar"} for c in e.commits)
    initial_quotes = [c.command.payload for c in e.commits
                      if c.command.actor_id == "liquidity_provider" and c.command.kind == "market.submit"][:6]
    assert len(initial_quotes) == 6
    assert {o.price for o in initial_quotes} == {9990, 10010}
    artifact = json.loads(MarketPlugin().artifacts(e)["portfolio_allocation.json"])
    row = next(a for a in artifact["accounts"] if a["account_id"] == "liquidity_provider")
    assert row["initial_cash_minor"] == 120000
    assert all(p["initial_quantity"] == 4 for p in row["positions"])
    assert build_engine(RunConfig.model_validate(cfg)).run() == result


def test_maker_target_must_fit_inventory_limit():
    from quorum.packs.market.agents import MakerOptions
    with pytest.raises(ValueError, match="target"):
        MakerOptions(inventory_target=9, max_inventory=8)


@pytest.mark.parametrize("cash,inventory", [(0, 0), (15000, 4), (120000, 8)])
def test_maker_respects_cash_across_symbols_and_inventory_ceiling(monkeypatch, cash, inventory):
    from types import SimpleNamespace

    from quorum.packs.market import agents
    e = build_engine(liquidity_configs()[1])
    private = private_snapshot(e.state, "liquidity_provider")
    private = replace(private, account=replace(private.account, cash=cash,
        positions=tuple(replace(p, quantity=inventory) for p in private.account.positions)))
    monkeypatch.setattr(agents, "observations", lambda *_: (public_snapshot(e.state, 0), private))
    policy = next(a.policy for a in e.actors if a.actor_id == "liquidity_provider")
    orders = [p.payload for p in policy.decide(None, SimpleNamespace(decision_index=0))]
    assert sum(o.quantity*o.price for o in orders if o.side == "buy") <= cash
    assert all(o.quantity <= (8-inventory if o.side == "buy" else inventory) for o in orders)
    if inventory == 8:
        assert all(o.side == "sell" for o in orders)
    if cash == inventory == 0:
        assert orders == []


@pytest.mark.parametrize("price,side", [(7000, "sell"), (13000, "buy")])
def test_maker_withdraws_side_outside_band_instead_of_collapsing_spread(monkeypatch, price, side):
    from types import SimpleNamespace

    from quorum.packs.market import agents
    e = build_engine(liquidity_configs()[1])
    private = private_snapshot(e.state, "liquidity_provider")
    public = public_snapshot(e.state, 0)
    public = replace(public, assets=tuple(replace(a, last_price=price) for a in public.assets))
    monkeypatch.setattr(agents, "observations", lambda *_: (public, private))
    policy = next(a.policy for a in e.actors if a.actor_id == "liquidity_provider")
    orders = [p.payload for p in policy.decide(None, SimpleNamespace(decision_index=0))]
    assert len(orders) == 3 and all(o.side == side for o in orders)
    assert all(7000 <= o.price <= 13000 for o in orders)
