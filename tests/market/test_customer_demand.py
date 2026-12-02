import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from quorum.core.config import RunConfig
from quorum.packs.market import demand
from quorum.packs.market.data import private_snapshot, public_snapshot
from quorum.packs.market.plugin import build_engine, validate_scenario
from quorum.packs.market.types import CustomerOrder, DemandSnapshot


def config(rounds=6):
    data = yaml.safe_load(Path("configs/market/market_continuous_smoke.yaml").read_text(encoding="utf-8"))
    data["engine"]["end_time_us"] = rounds * 1000000
    data["engine"]["model_budget"]["require_usage"] = False
    for profile in data["scenario_params"]["model_profiles"]:
        data["scenario_params"]["model_profiles"][profile] = dict(input_token_limit=16384,
            fake_response='{"action":"hold","reasoning":"Test hold."}')
    return RunConfig.model_validate(data)


@pytest.mark.parametrize("patch, message", [
    ({"information_space_feeds": None}, "information_space_feeds"),
    ({"customer_demand": {"deadline_rounds": 11}}, "overlap"),
    ({"customer_demand": {"reward_variation_minor": 15000}}, "positive"),
    ({"customer_demand": {"treasury_cash": 1}}, "treasury"),
    ({"clearing": {"settlement_lag_sessions": 1}}, "immediate"),
])
def test_invalid_scenario_fails_before_calls(patch, message):
    data = config().model_dump()
    data["scenario_params"].update(patch)
    with pytest.raises(ValueError, match=message):
        validate_scenario(RunConfig.model_validate(data))


def test_seeded_arrivals_are_independent_of_actions_and_alternate_needs():
    engine = build_engine(config(12))
    state = engine.state
    one, _ = demand.tick(state, 0, 0, 7, 12000000)
    same, _ = demand.tick(state, 0, 0, 7, 12000000)
    other, _ = demand.tick(state, 0, 0, 8, 12000000)
    assert one == same and one.customer_orders != other.customer_orders
    later, _ = demand.tick(one, 3, 3000000, 7, 12000000)
    for order in one.customer_orders:
        next_order = next(o for o in later.customer_orders if o.account_id == order.account_id and o.arrived_at_us == 3000000)
        assert order.symbol != next_order.symbol
    engine.scenario.assert_invariants(later)


def test_fulfillment_consumes_inventory_and_rewards_only_once():
    engine = build_engine(config())
    order = CustomerOrder(order_id="customer-test", account_id="trader_1", symbol="ENERGY",
        quantity=1, reward_minor=15000, arrived_at_us=0, deadline_us=2000000)
    state = replace(engine.state, customer_orders=(order,))
    final, events = demand.fulfill(state, 1)
    assert final.customer_orders[0].status == "fulfilled"
    assert final.accounts[0].cash == state.accounts[0].cash + 15000
    assert final.instruments[0].issued_shares == state.instruments[0].issued_shares - 1
    assert demand.fulfill(final, 2) == (final, [])
    assert {e.kind for e in events} == {"market.customer_fulfilled", "market.consumption_reward"}
    engine.scenario.assert_invariants(final)


def test_deadline_is_exclusive_and_reserved_stock_is_not_consumed():
    engine = build_engine(config())
    order = CustomerOrder(order_id="test", account_id="trader_1", symbol="ENERGY",
        quantity=1, reward_minor=15000, arrived_at_us=0, deadline_us=2000000)
    state = replace(engine.state, customer_orders=(order,))
    assert demand.fulfill(state, 2000000) == (state, [])
    a = state.accounts[0]
    reserved = replace(state, accounts=(replace(a, positions=(replace(a.positions[0], reserved=1), *a.positions[1:])), *state.accounts[1:]))
    assert demand.fulfill(reserved, 1) == (reserved, [])
    expired, _ = demand.tick(state, 2, 2000000, 7, 3000000)
    assert expired.customer_orders[0].status == "expired"


def test_private_projection_never_contains_other_customers_or_future_orders():
    engine = build_engine(config())
    state, _ = demand.tick(engine.state, 0, 0, 7, 6000000)
    snapshot = private_snapshot(state, "trader_1")
    assert isinstance(snapshot, DemandSnapshot) and snapshot.customer_orders
    assert all(o.account_id == "trader_1" and o.arrived_at_us == 0 for o in snapshot.customer_orders)
    assert all(f.account_id == "trader_1" for f in snapshot.recent_flows)
    assert "customer" not in repr(public_snapshot(state, 0)).lower()


def test_private_routes_reject_cross_agent_leaks():
    data = config().model_dump()
    private = next(s for s in data["engine"]["information_spaces"]["spaces"] if s["space_id"] == "trader_1_private")
    private["readers"].append("trader_2")
    with pytest.raises(ValueError, match="exactly one reader"):
        validate_scenario(RunConfig.model_validate(data))


def test_full_engine_rounds_prompt_isolation_and_replay():
    cfg = config()
    engine = build_engine(cfg)
    result = engine.run()
    assert result.status == "completed", result.error
    assert len(engine.models.records) == 60
    for record in engine.models.records:
        assert record.result.status == "success"
        text = record.request.prompt
        assert text.startswith("Respond only in JSON!!")
        assert "You may BUY and SELL" in text
        context = json.loads(text.split("Context: ", 1)[1])
        assert all(o["account_id"] == record.request.key.actor_id for o in context["customer_orders"])
        assert not context["private_schedules"]
    replay = build_engine(cfg, tuple(engine.models.records))
    assert replay.run() == result
    replay.models.assert_replay_consumed()


def test_persistent_sell_reservation_blocks_consumption_until_cancel():
    from quorum.core.contracts import CommandEnvelope, Phase
    from quorum.packs.market import broker
    from quorum.packs.market.types import Cancel, Submit
    engine = build_engine(config())
    state = engine.state
    command = CommandEnvelope(command_id="sell", actor_id="trader_1", due_time_us=1,
        phase=Phase.ACTION, sequence=1, causal_id=None, kind="market.submit",
        payload=Submit(symbol="ENERGY", side="sell", quantity=1, price=11000, time_in_force="GTC"))
    state, outcome = broker.apply(state, command)
    order = CustomerOrder(order_id="reserved-test", account_id="trader_1", symbol="ENERGY",
        quantity=1, reward_minor=15000, arrived_at_us=0, deadline_us=2000000)
    state = replace(state, customer_orders=(order,))
    assert demand.fulfill(state, 1) == (state, [])
    state, _ = broker.apply(state, replace(command, command_id="cancel", kind="market.cancel",
        payload=Cancel(order_id=outcome.order.order_id)))
    state, _ = demand.fulfill(state, 2)
    assert state.customer_orders[0].status == "fulfilled"
    engine.scenario.assert_invariants(state)


def test_metrics_artifacts_and_timeline_views(tmp_path):
    from quorum.packs.market.presentation import event_summary, series_points, state_facts
    from quorum.runner import build_engine as recorded_engine
    from quorum.runner import run_artifacts
    cfg = config()
    engine = recorded_engine(cfg)
    artifacts = run_artifacts(engine)
    assert engine.run().status == "completed"
    report = json.loads(artifacts["customer_demand.json"])
    assert report["summary"]["expired_orders"] > 0
    assert report["summary"]["rewards_minor"] == sum(o["reward_minor"] for o in report["orders"] if o["status"] == "fulfilled")
    assert "allocative_efficiency.json" not in artifacts
    snapshot = engine.registry.codec.encode(engine.snapshot())
    facts = state_facts(snapshot, cfg.model_dump())
    assert any(f.chart_key == "market.inventory.cash" for f in facts)
    assert any(f.chart_key == "market.demand.ENERGY" for f in facts)
    assert not any(f.subject == "__customers" for f in facts)
    assert series_points(snapshot, "market.price:ENERGY")
    event = next(e for e in engine.events if e.kind == "market.customer_arrived")
    summary = event_summary(event.kind, engine.registry.codec.encode(event.payload)["fields"], cfg.model_dump())
    assert summary.title == "Customer order arrived" and "private" in summary.scope
    assert engine.metrics_result.expired_orders == report["summary"]["expired_orders"]


def test_repeated_cycles_trade_and_roles_change_with_delivered_demand():
    from quorum.core.models import AdapterResponse
    from quorum.runner import build_engine as recorded_engine
    cfg = config(18)
    data = cfg.model_dump()
    data["engine"]["model_budget"].update(max_calls=180, max_tokens=4000000)
    # Two agents suffice for a four-cycle economic regression; ten-agent coverage
    # is exercised by the separate smoke and privacy tests.
    data["actors"] = data["actors"][:2]
    actors = {a["actor_id"] for a in data["actors"]}
    params = data["scenario_params"]
    params["accounts"] = params["accounts"][:2]
    for instrument in params["instruments"]:
        instrument["issued_shares"] = 2
    feeds = params["information_space_feeds"]
    feeds["private_sources"] = {k:v for k,v in feeds["private_sources"].items() if k in actors}
    topology = data["engine"]["information_spaces"]
    keep = {"world", "public"} | {name for a in actors for name in (a+"_source", a+"_private")}
    topology["spaces"] = [space for space in topology["spaces"] if space["space_id"] in keep]
    for space in topology["spaces"]:
        space["readers"] = [a for a in space["readers"] if a in actors]
    topology["routes"] = [r for r in topology["routes"] if r["source"] in keep and r["destination"] in keep]
    engine = recorded_engine(RunConfig.model_validate(data))
    class CustomerTrader:
        def complete(self, request, timeout_seconds):
            ctx = json.loads(request.prompt.split("Context: ", 1)[1])
            needs = {a["asset_id"]: sum(o["quantity"] for o in ctx["customer_orders"]
                if o["status"] == "active" and o["symbol"] == a["asset_id"]) for a in ctx["assets"]}
            positions = {p["symbol"]: p["available_quantity"] for p in ctx["account"]["positions"]}
            active = [o for o in ctx["orders"] if o["status"] == "open"]
            action = {"action": "hold", "reasoning": "No beneficial action."}
            stale = next((o for o in active if o["side"] == "buy" and needs[o["asset_id"]] == 0
                          or o["side"] == "sell" and needs[o["asset_id"]] > 0), None)
            if stale:
                action = dict(action="cancel", order_id=stale["order_id"])
            else:
                for asset in ctx["assets"]:
                    symbol = asset["asset_id"]
                    if any(o["asset_id"] == symbol for o in active):
                        continue
                    short = needs[symbol] - positions[symbol]
                    if short > 0:
                        action = dict(action="buy", symbol=symbol, quantity=min(3, short), price=10000, time_in_force="GTC")
                        break
                    surplus = positions[symbol] - needs[symbol]
                    if surplus > 0:
                        action = dict(action="sell", symbol=symbol, quantity=min(3, surplus), price=10000, time_in_force="GTC")
                        break
            action["reasoning"] = "Trade against delivered customer demand and available inventory."
            return AdapterResponse(text=json.dumps(action), model_version="deterministic-test")
    engine.models.adapter = CustomerTrader()
    result = engine.run()
    assert result.status == "completed", result.error
    state = engine.state
    assert len(state.trades) > 3 and max(t.time_us for t in state.trades) >= 12000000
    assert {t.buyer for t in state.trades} & {t.seller for t in state.trades}
    assert demand.measures(state)["fulfilled_orders"] > 0
    engine.scenario.assert_invariants(state)
    for actor in state.setup.actor_ids:
        account = next(a for a in state.accounts if a.account_id == actor)
        initial = next(a for a in state.setup.accounts if a.account_id == actor)
        m = demand.measures(state, actor)
        assert account.cash - initial.cash == m["rewards_minor"] + m["trading_cash_flow_minor"]
