import json

import pytest

from quorum.core.config import RunConfig
from quorum.packs.market.plugin import build_engine, validate_scenario


def config(rounds=6):
    actors = ["A", "B"]
    spaces = [dict(space_id="world", kind="world", system_write=True), dict(space_id="public", readers=actors)]
    routes = [dict(route_id="public", source="world", destination="public")]
    for actor in actors:
        spaces.extend([dict(space_id=actor+"_source", kind="world", system_write=True),
                       dict(space_id=actor+"_private", kind="private", readers=[actor])])
        routes.append(dict(route_id=actor, source=actor+"_source", destination=actor+"_private"))
    return RunConfig.model_validate(dict(scenario="market", run_id="portfolio-test", episode_id="paired",
        engine=dict(seed=7, end_time_us=rounds*100, decision_interval_us=100,
            information_spaces=dict(spaces=spaces, routes=routes),
            model_budget=dict(max_calls=100, max_tokens=2000000)),
        actors=[dict(actor_id=a, policy="model", params=dict(negotiation=True, quantity=2)) for a in actors],
        scenario_params=dict(instruments=[dict(symbol="X", reference_price_minor=10000, issued_shares=4)],
            accounts=[dict(account_id=a, settled_cash=100000, positions={"X": 2}) for a in actors],
            models=dict(input_token_limit=16384, fake_response='{"action":"hold","reasoning":"Test hold."}'),
            broker=dict(gateway_latency_us=1),
            information_space_feeds=dict(public_source="world", private_sources={a:a+"_source" for a in actors}),
            portfolio=dict(values=[dict(account_id=a, symbol="X", intercept_minor=v, slope_minor=1000, max_shares=4)
                for a,v in [("A",13000),("B",11000)]], events=[dict(event_id="rotation", at_round=3,
                    effects=[dict(kind="preference_shift",symbol="X",agents=["A"],delta=-4000),
                             dict(kind="preference_shift",symbol="X",agents=["B"],delta=4000)],
                    publications=[dict(text="Portfolio demand rotates at {round}."),
                                  dict(audience="private", agents=["A"], text="Your client reduced its X exposure.", delay_rounds=1)])]))))


def test_actual_prompts_obey_private_news_delay_and_own_values():
    cfg = config()
    engine = build_engine(cfg)
    result = engine.run()
    assert result.status == "completed", result.error
    assert len(engine.models.records) == 12
    for record in engine.models.records:
        ctx = json.loads(record.request.prompt.split("Context: ")[1])
        assert all(v["account_id"] == record.request.key.actor_id for v in ctx["portfolio_values"])
        private_news = [n for n in ctx["news"] if "Your client" in n["text"]]
        assert bool(private_news) == (record.request.key.actor_id == "A" and record.request.key.decision_index >= 4)
        assert not any("optimum" in k for k in ctx)
    replay = build_engine(cfg, tuple(engine.models.records))
    assert replay.run() == result
    replay.models.assert_replay_consumed()


def test_news_only_private_route_cannot_leak():
    data = config().model_dump()
    data["engine"]["information_spaces"]["routes"].append(dict(route_id="leak", source="A_source", destination="B_private", kinds=["market.news"]))
    with pytest.raises(ValueError, match="another agent"):
        validate_scenario(RunConfig.model_validate(data))


def test_other_agents_private_change_does_not_leak_through_period_metadata():
    from quorum.packs.market.data import private_snapshot, public_snapshot
    from quorum.packs.market.portfolio_events import apply
    from quorum.packs.market.types import PortfolioChange, PortfolioEvent
    s = build_engine(config()).state
    changed, _ = apply(s, PortfolioChange(effects=(PortfolioEvent(event_id="private", kind="preference_shift",
        symbol="X", agents=("B",), delta=1000),)), 100)
    assert changed.period_index != s.period_index
    assert private_snapshot(s, "A") == private_snapshot(changed, "A")
    assert private_snapshot(s, "B") != private_snapshot(changed, "B")
    assert public_snapshot(s, 100) == public_snapshot(changed, 100)


def test_unsafe_economic_schedules_fail_before_any_calls():
    for change, message in [(dict(kind="risk_change", symbol="X", agents=["A"], delta=-1001), "slopes"),
                            (dict(kind="preference_shift", symbol="UNKNOWN", agents=["A"], delta=1), "unknown")]:
        data = config().model_dump()
        data["scenario_params"]["portfolio"]["events"][0]["effects"] = [change]
        with pytest.raises(ValueError, match=message):
            validate_scenario(RunConfig.model_validate(data))


def test_position_limit_counts_resting_buys_and_preserves_existing_order_on_failed_replace():
    from dataclasses import replace

    from quorum.core.contracts import CommandEnvelope, Phase
    from quorum.packs.market import broker
    from quorum.packs.market.types import Replace, Submit
    s = build_engine(config()).state
    command = CommandEnvelope(command_id="buy",actor_id="A",due_time_us=1,phase=Phase.ACTION,sequence=1,
        causal_id=None,kind="market.submit",payload=Submit(symbol="X",side="buy",quantity=2,price=9000))
    s, outcome = broker.apply(s,command)
    with pytest.raises(ValueError, match="portfolio_position_limit"):
        broker.apply(s, replace(command,command_id="buy-again",payload=Submit(symbol="X",side="buy",quantity=1,price=9000)))
    with pytest.raises(ValueError, match="portfolio_position_limit"):
        broker.apply(s, replace(command,command_id="replace",kind="market.replace",payload=Replace(order_id=outcome.order.order_id,quantity=3,price=9000)))
    assert s.orders[0].remaining == 2


class TradingAdapter:
    def complete(self, request, timeout_seconds):
        from quorum.core.models import AdapterResponse
        actor, index = request.key.actor_id, request.key.decision_index
        action = {"action": "hold"}
        if (actor, index) in {("B", 0), ("A", 3)}:
            action = dict(action="sell", symbol="X", quantity=1 if index == 0 else 2, price=10000, time_in_force="GTC")
        if (actor, index) in {("A", 1), ("B", 4)}:
            action = dict(action="buy", symbol="X", quantity=1 if index == 1 else 2, price=10000, time_in_force="GTC")
        action["reasoning"] = "Test beneficial trading before and after changed portfolio preferences."
        return AdapterResponse(text=json.dumps(action), model_version="test")


def test_two_sided_trading_reopens_gains_and_preserves_reservations():
    from quorum.packs.market.portfolio import measures
    cfg = config()
    engine = build_engine(cfg)
    engine.models.adapter = TradingAdapter()
    result = engine.run()
    assert result.status == "completed", result.error
    trades = engine.state.trades
    assert len(trades) == 2 and {t.buyer for t in trades} == {"A", "B"}
    assert engine.state.periods[0].actual_welfare_minor == engine.state.periods[0].optimal_welfare_minor
    assert measures(engine.state)["period_allocative_efficiency_percent"] == 80
    assert measures(engine.state)["allocative_efficiency_percent"] == 100 * 13000 / 16000
    engine.scenario.assert_invariants(engine.state)
