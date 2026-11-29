from copy import deepcopy
from dataclasses import replace

import pytest

from quorum.core.config import RunConfig
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.core.spaces import SpaceItem
from quorum.packs.market.efficiency import interval_measure, measure
from quorum.packs.market.types import Cancel, PrivateValues, Replace, Submit, Trade
from quorum.runner import build_engine
from tests.market.test_feeds_agents import delivered


def with_spaces(data, delay=0):
    actors = [a["actor_id"] for a in data["actors"]]
    data["scenario_params"]["information_space_feeds"] = {
        "public_source": "world", "private_sources": {a: "source_" + a for a in actors}}
    data["engine"]["information_spaces"] = {"spaces": [
        {"space_id": "world", "kind": "world", "system_write": True},
        {"space_id": "public", "readers": actors},
        *({"space_id": "source_" + a, "kind": "world", "system_write": True} for a in actors),
        *({"space_id": "private_" + a, "kind": "private", "readers": [a]} for a in actors)],
        "routes": [{"route_id": "public", "source": "world", "destination": "public",
                    "transforms": [{"kind": "delay", "delay_us": delay}]},
                   *({"route_id": a, "source": "source_" + a, "destination": "private_" + a,
                      "transforms": [{"kind": "delay", "delay_us": delay}]} for a in actors)]}
    return RunConfig.model_validate(data)


def configuration(buy=(120, 100), sell=(70, 90), lot=1):
    return with_spaces({
        "scenario": "market", "run_id": "efficiency-test",
        "engine": {"end_time_us": 30, "decision_interval_us": 10},
        "actors": [{"actor_id": "buyer", "policy": "idle"}, {"actor_id": "seller", "policy": "idle"}],
        "scenario_params": {
            "instruments": [{"symbol": "ACME", "issued_shares": len(sell)*lot,
                             "reference_price_minor": 100, "lot_size": lot}],
            "accounts": [{"account_id": "buyer", "settled_cash": 100000},
                         {"account_id": "seller", "positions": {"ACME": len(sell)*lot}}],
            "private_values": [
                {"account_id": "buyer", "symbol": "ACME", "side": "buy", "values_minor": list(buy)},
                {"account_id": "seller", "symbol": "ACME", "side": "sell", "values_minor": list(sell)}]}})


def trade(index=1, price=100, quantity=1):
    return Trade(trade_id=str(index), symbol="ACME", quantity=quantity, price=price,
                 buyer="buyer", seller="seller", buy_order_id="b", sell_order_id="s", time_us=index)


def test_slice_efficiency_boundaries_remaining_capacity_and_missing_values():
    state = replace(build_engine(configuration()).state, trades=(trade(0), trade(10)))
    welfare = measure(state)
    assert interval_measure(state, 0, 0, welfare)[0] is None
    assert interval_measure(state, 0, 10, welfare)[0] == pytest.approx(100 * 50 / 60)
    assert interval_measure(state, 10, 20, welfare)[0] == 100  # Remaining gain is 10, not 60.
    assert interval_measure(state, 20, 30, welfare)[0] is None
    assert 'undefined' in interval_measure(state, 20, 30, welfare)[1]
    empty = replace(state, trades=())
    assert interval_measure(empty, 0, 10, measure(empty))[0] == 0


def test_slice_efficiency_retains_losses_and_quantity_weighting():
    state = replace(build_engine(configuration(buy=(120, 60), sell=(70, 200), lot=2)).state,
                    trades=(trade(1, quantity=2), trade(2, quantity=2)))
    value, explanation = interval_measure(state, 0, 10, measure(state))
    assert value == -180
    assert 'realized gains -180' in explanation and 'slice start 100' in explanation


def test_surplus_identity_price_transfers_and_trade_time_series():
    state = build_engine(configuration()).state
    initial = measure(state)
    assert initial["maximum_surplus_minor"] == 60
    assert initial["allocative_efficiency_percent"] == 0
    result = measure(replace(state, trades=(trade(price=80), trade(2, price=110))))
    assert result["buyer_surplus_minor"] == 30
    assert result["seller_surplus_minor"] == 30
    assert result["realized_surplus_minor"] == 60
    assert result["allocative_efficiency_percent"] == 100
    assert [p["realized_surplus_minor"] for p in result["series"]] == [0, 50, 60]
    assert sum(result["agent_surplus_minor"].values()) == 60
    shifted = measure(replace(state, trades=(trade(price=90), trade(2, price=120))))
    assert shifted["buyer_surplus_minor"] == 10
    assert shifted["seller_surplus_minor"] == 50
    assert shifted["allocative_efficiency_percent"] == 100


def test_lots_partial_completion_losses_and_undefined_denominator():
    state = build_engine(configuration(lot=2)).state
    result = measure(replace(state, trades=(trade(quantity=2),)))
    assert result["maximum_surplus_minor"] == 120
    assert result["realized_surplus_minor"] == 100
    assert result["allocative_efficiency_percent"] == pytest.approx(100*100/120)
    state = build_engine(configuration(buy=(120, 60))).state
    result = measure(replace(state, trades=(trade(), trade(2))))
    assert result["realized_surplus_minor"] == 20
    assert result["allocative_efficiency_percent"] == 40  # The second trade destroys 30 of surplus.
    state = build_engine(configuration(buy=(120, 60), sell=(70, 200))).state
    result = measure(replace(state, trades=(trade(), trade(2))))
    assert result["allocative_efficiency_percent"] == -180  # Losses must not be clipped to zero.
    state = build_engine(configuration(buy=(60,), sell=(70,))).state
    result = measure(replace(state, trades=(trade(),)))
    assert result["realized_surplus_minor"] == -10
    assert result["allocative_efficiency_percent"] is None and result["efficiency_missing_reason"]


def test_private_delivery_and_authoritative_capacity():
    engine = build_engine(configuration())
    for at, actor, side, quantity in [(1, "seller", "sell", 1), (2, "buyer", "buy", 1),
                                       (3, "buyer", "buy", 2), (4, "buyer", "sell", 1)]:
        engine.scheduler.schedule(ScheduledRequest(due_time_us=at, phase=Phase.ACTION,
            actor_id=actor, kind="market.submit", payload=Submit(symbol="ACME", side=side, quantity=quantity, price=100)))
    assert engine.run().status == "completed"
    assert len(engine.state.trades) == 1
    reasons = [c.outcome.reason_code for c in engine.commits if c.command.kind == "market.submit"]
    assert "private_value_capacity_exceeded" in str(reasons)
    assert "no_private_value_schedule_for_side" in str(reasons)
    for actor in ("buyer", "seller"):
        view = delivered(engine, actor, 20)
        own = next(v.payload for v in view.private_data if isinstance(v, SpaceItem) and isinstance(v.payload, PrivateValues))
        assert all(v.account_id == actor for v in own.schedules)
        assert not any(isinstance(v, SpaceItem) and isinstance(v.payload, PrivateValues) for v in view.public_data)
    assert engine.spaces.sources
    assert not any(e.kind == "core.publish" and isinstance(e.payload.payload, PrivateValues) for e in engine.events)
    # Registered new records round trip without changing legacy record schemas.
    assert engine.registry.codec.loads(engine.registry.codec.dumps(engine.state)) == engine.state


@pytest.mark.parametrize("mutation", [
    lambda p: p["private_values"][0].update(values_minor=[100, 120]),
    lambda p: p["private_values"][1].update(values_minor=[90, 70]),
    lambda p: p["private_values"][0].update(values_minor=[True]),
    lambda p: p["private_values"][0].update(account_id="missing"),
    lambda p: p["private_values"].append(deepcopy(p["private_values"][0])),
    lambda p: p["private_values"][1].update(values_minor=[70, 80, 90]),
    lambda p: p["accounts"][0].update(settled_cash=1),
    lambda p: p.update(clearing={"maker_fee_bps": 1}),
    lambda p: p.update(clearing={"settlement_lag_sessions": 1}),
    lambda p: p.update(corporate_actions=[{"kind":"split","action_id":"split","symbol":"ACME","time_us":10,"ratio":2}]),
])
def test_invalid_benchmark_fails_before_execution(mutation):
    data = configuration().model_dump()
    mutation(data["scenario_params"])
    with pytest.raises(ValueError):
        build_engine(RunConfig.model_validate(data))


def test_incomplete_or_overcapacity_trades_fail_instead_of_fabricating_efficiency():
    state = build_engine(configuration()).state
    for item in (replace(trade(), buyer="unknown"), trade(quantity=3), replace(trade(), unit_factor=2)):
        with pytest.raises(ValueError):
            measure(replace(state, trades=(item,)))


def test_optimum_matches_exhaustive_assignment_including_untraded_agents():
    from itertools import permutations
    from random import Random

    rng = Random(21)
    for _ in range(30):
        buyers = [rng.randrange(50, 151) for _ in range(4)]
        sellers = [rng.randrange(50, 151) for _ in range(4)]
        raw = configuration().model_dump()
        p = raw["scenario_params"]
        p["instruments"][0]["issued_shares"] = 4
        p["accounts"] = [{"account_id": f"b{i}", "settled_cash": 1000} for i in range(4)] + [
            {"account_id": f"s{i}", "positions": {"ACME": 1}} for i in range(4)]
        p["private_values"] = [{"account_id": f"{prefix}{i}", "symbol": "ACME", "side": side,
                                "values_minor": [value]} for prefix, side, values in
                               [("b", "buy", buyers), ("s", "sell", sellers)] for i, value in enumerate(values)]
        raw["actors"] = []
        actual = measure(build_engine(with_spaces(raw)).state)
        optimum = max(sum(max(0, b - c) for b, c in zip(buyers, permutation)) for permutation in permutations(sellers))
        assert actual["maximum_surplus_minor"] == optimum
        assert actual["realized_surplus_minor"] == 0  # Untraded opportunities still count.


def test_capacity_reserves_outstanding_orders_and_replace_excludes_itself():
    engine = build_engine(configuration())
    first = engine.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION,
        actor_id="buyer", kind="market.submit", payload=Submit(symbol="ACME", side="buy", quantity=1, price=100)))
    for at, kind, payload in [(2, "replace", Replace(order_id=first.command_id, quantity=2, price=100)),
                              (3, "submit", Submit(symbol="ACME", side="buy", quantity=1, price=100)),
                              (4, "cancel", Cancel(order_id=first.command_id)),
                              (5, "submit", Submit(symbol="ACME", side="buy", quantity=2, price=100))]:
        engine.scheduler.schedule(ScheduledRequest(due_time_us=at, phase=Phase.ACTION,
            actor_id="buyer", kind="market." + kind, payload=payload))
    assert engine.run().status == "completed"
    outcomes = [c.outcome for c in engine.commits if c.command.actor_id == "buyer" and c.command.kind.startswith("market.")]
    assert [o.accepted for o in outcomes] == [True, True, False, True, True]
