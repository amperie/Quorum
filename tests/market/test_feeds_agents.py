from random import Random
from types import SimpleNamespace

import pytest

from quorum.core.config import RunConfig
from quorum.core.contracts import AgentView, Phase, ScheduledRequest
from quorum.core.delivery import DeliveryStore
from quorum.packs.market.agents import MarketPolicy, options
from quorum.packs.market.config import MarketModelConfig
from quorum.packs.market.data import private_snapshot, public_snapshot
from quorum.packs.market.types import PrivateSnapshot, PublicSnapshot, Submit, ValueSignal
from quorum.runner import build_engine, replay_config, run_config


def config(actors=None, latency=0, end=50):
    return RunConfig.model_validate({
        "scenario": "market", "run_id": "feed-test",
        "engine": {"end_time_us": end, "decision_interval_us": 10},
        "actors": actors or [{"actor_id": "A", "policy": "idle"}, {"actor_id": "B", "policy": "idle"}],
        "scenario_params": {
            "instruments": [{"symbol": "ACME", "issued_shares": 20}],
            "accounts": [{"account_id": "A", "settled_cash": 100000, "positions": {"ACME": 10}},
                         {"account_id": "B", "settled_cash": 100000, "positions": {"ACME": 10}}],
            "data": {"public_latency_us": latency, "private_latency_us": latency},
            "broker": {"gateway_latency_us": 1},
        },
    })


def context(index=0):
    return SimpleNamespace(time_us=index*10, decision_index=index, rng=Random(3), models=None)


def delivered(e, actor, time):
    return DeliveryStore.view(e.delivery, actor, time)


def private(e, actor, time):
    return next(v for v in delivered(e, actor, time).private_data if isinstance(v, PrivateSnapshot))


def test_delayed_initial_and_changed_account_snapshots_and_anonymous_depth():
    e = build_engine(config(latency=5))
    e.scheduler.schedule(ScheduledRequest(due_time_us=10, phase=Phase.ACTION,
        actor_id="A", kind="market.submit", payload=Submit(symbol="ACME", side="buy", quantity=2, price=9990)))
    assert e.run().status == "completed"
    assert delivered(e, "A", 4).private_data == ()
    assert private(e, "A", 5).account.reserved_cash == 0
    assert private(e, "A", 14).orders == ()
    assert private(e, "A", 15).account.reserved_cash == 19980
    assert private(e, "B", 15).orders == ()
    public = next(v for v in delivered(e, "B", 15).public_data if isinstance(v, PublicSnapshot))
    assert public.assets[0].bids[0].quantity == 2
    assert "account_id" not in repr(public) and "order_id" not in repr(public)
    assert "fundamental" not in repr(public) and "policy" not in repr(public)
    assert e.scenario.view_for(e.state, "A", 15).private_data == ()


def test_initial_feed_precedes_first_decision_but_action_updates_wait_one_microsecond():
    cfg = config([{"actor_id": "A", "policy": "scripted", "latency_us": 0,
                   "params": {"orders": [{"decision_index": 0, "symbol": "ACME",
                   "side": "buy", "quantity": 1, "price": 9900, "time_in_force": "GTC"}]}}])
    e = build_engine(cfg)
    assert e.run().status == "completed"
    assert len(e.state.orders) == 1
    assert private(e, "A", 0).orders == ()
    assert private(e, "A", 1).orders[0].remaining == 1


def test_value_signal_is_private_and_does_not_contain_future_shock():
    cfg = config([{"actor_id": "A", "policy": "fundamental", "params": {"noise_ticks": 0}},
                  {"actor_id": "B", "policy": "idle"}]).model_dump()
    cfg["scenario_params"]["fundamental_shocks"] = [{"symbol": "ACME", "time_us": 15, "delta_minor": 100}]
    e = build_engine(RunConfig.model_validate(cfg))
    assert e.run().status == "completed"
    def signal(t):
        return next(v for v in delivered(e, "A", t).private_data if isinstance(v, ValueSignal))
    assert signal(0).values[0].price == 10000
    assert signal(10).values[0].price == 10000
    assert signal(20).values[0].price == 10100
    assert not any(isinstance(v, ValueSignal) for v in delivered(e, "B", 40).private_data)


@pytest.mark.parametrize("policy,params", [
    ("unknown", {}), ("noise", {"probability_bps": 10001}),
    ("noise", {"quantity": True}), ("idle", {"secret": 1}),
    ("parent", {}), ("momentum", {"symbols": ["UNKNOWN"]}),
    ("fundamental", {"symbols": ["ACME", "ACME"]}),
])
def test_bad_policy_configuration_fails_before_artifacts(tmp_path, policy, params):
    with pytest.raises(ValueError):
        run_config(config([{"actor_id": "A", "policy": policy, "params": params}]), tmp_path/"bad")
    assert not (tmp_path/"bad").exists()


def test_maker_quotes_finite_inventory_and_cash():
    cfg = config([{"actor_id": "A", "policy": "market_maker", "params": {"quantity": 100}}])
    e = build_engine(cfg)
    assert e.run().status == "completed"
    own = [o for o in e.state.orders if o.status == "open"]
    assert sum(o.remaining for o in own if o.side == "sell") <= 10
    assert sum(o.price*o.remaining for o in own if o.side == "buy") <= 100000


def test_stale_view_dedup_does_not_stack_maker_quotes():
    cfg = config([{"actor_id": "A", "policy": "market_maker"}], latency=25, end=100)
    e = build_engine(cfg)
    assert e.run().status == "completed"
    assert len(e.state.orders) == 2


def test_parent_cap_with_delayed_feedback_and_real_fills():
    cfg = config([
        {"actor_id": "B", "policy": "market_maker", "params": {"quantity": 10, "skew_ticks": 0}},
        {"actor_id": "A", "policy": "parent", "params": {"symbols": ["ACME"],
            "quantity": 2, "total_quantity": 3, "limit_price": 10010}}],
        latency=15, end=150)
    e = build_engine(cfg)
    assert e.run().status == "completed"
    assert sum(t.quantity for t in e.state.trades if t.buyer == "A") == 3


def test_seeded_noise_is_pure_and_uses_no_undelivered_state():
    cfg = config([{"actor_id": "A", "policy": "noise", "params": {"probability_bps": 10000}}])
    e = build_engine(cfg)
    actor = cfg.actors[0]
    policy = MarketPolicy(actor.policy, options(actor, {"ACME"}), cfg.run_id, MarketModelConfig())
    assert policy.decide(AgentView(actor_id="A", as_of_time_us=0), context()) == []
    view = AgentView(actor_id="A", as_of_time_us=0,
        public_data=(public_snapshot(e.state, 0),), private_data=(private_snapshot(e.state, "A"),))
    assert policy.decide(view, context()) == policy.decide(view, context())
    assert len(policy.decide(view, context())) == 1


def test_market_feed_and_fake_model_replay_without_network(tmp_path, monkeypatch):
    import socket
    original = socket.socket
    class OfflineSocket(original):
        def connect(self, address):
            assert address[0] in {"127.0.0.1", "::1"}, "external network"
            return super().connect(address)
        def connect_ex(self, address):
            assert address[0] in {"127.0.0.1", "::1"}, "external network"
            return super().connect_ex(address)
    # Windows asyncio creates a local socket pair for its event loop.
    monkeypatch.setattr(socket, "socket", OfflineSocket)
    cfg = config([{"actor_id": "A", "policy": "model"}]).model_dump()
    cfg["engine"]["model_budget"] = {"max_calls": 10, "max_tokens": 100000}
    cfg["scenario_params"]["models"] = {"fake_response": '{"action":"buy","symbol":"ACME","quantity":1,"price":10000}'}
    run = RunConfig.model_validate(cfg)
    result = run_config(run, tmp_path/"model")
    assert result.status == "completed"
    assert replay_config(tmp_path/"model") == result


def test_malformed_model_output_is_noop_and_recorded():
    cfg = config([{"actor_id": "A", "policy": "model"}]).model_dump()
    cfg["engine"]["model_budget"] = {"max_calls": 10, "max_tokens": 100000}
    cfg["scenario_params"]["models"] = {"fake_response": '{"action":"buy","quantity":true}'}
    e = build_engine(RunConfig.model_validate(cfg))
    assert e.run().status == "completed"
    assert not e.state.orders
    assert e.models.records and all(v.result.status != "success" for v in e.models.records)


def test_reentry_waits_for_cancel_receipt_then_rechecks_resources():
    from quorum.core.agents import CommandReceipt
    from quorum.packs.market.types import Reenter
    e = build_engine(config(latency=5))
    first = e.scheduler.schedule(ScheduledRequest(due_time_us=0, phase=Phase.ACTION, actor_id="A",
        kind="market.submit", payload=Submit(symbol="ACME", side="buy", price=9900, quantity=1)))
    e.scheduler.schedule(ScheduledRequest(due_time_us=10, phase=Phase.ACTION, actor_id="A",
        kind="market.reenter", payload=Reenter(cancel_order_id=first.command_id,
            order=Submit(symbol="ACME", side="buy", price=9900, quantity=2))))
    e.scheduler.schedule(ScheduledRequest(due_time_us=12, phase=Phase.ACTION, actor_id="A",
        kind="market.submit", payload=Submit(symbol="ACME", side="buy", price=10000, quantity=10)))
    assert e.run().status == "completed"
    receipts = [v for v in delivered(e, "A", 15).private_data if isinstance(v, CommandReceipt)]
    assert any(v.kind == "market.reenter" and v.accepted for v in receipts)
    child = next(c for c in e.commits if c.command.client_action_id and c.command.client_action_id.endswith(":reentry"))
    assert child.command.due_time_us == 16 and not child.outcome.accepted
    assert len(e.state.orders) == 2 and e.state.orders[0].status == "cancelled"
    assert e.state.accounts[0].reserved_cash == 100000


def test_momentum_ignores_pure_split_price_change():
    from dataclasses import replace

    from quorum.packs.market.types import PriceSample
    cfg = config([{"actor_id": "A", "policy": "momentum", "params": {"lookback": 2}}])
    e = build_engine(cfg)
    actor = cfg.actors[0]
    policy = MarketPolicy(actor.policy, options(actor, {"ACME"}), cfg.run_id, MarketModelConfig())
    public = public_snapshot(e.state, 0)
    public = replace(public, assets=(replace(public.assets[0], last_price=5000, unit_factor=2),),
        samples=(PriceSample(time_us=0, symbol="ACME", price=10000),
                 PriceSample(time_us=10, symbol="ACME", price=5000, unit_factor=2)))
    view = AgentView(actor_id="A", as_of_time_us=20, public_data=(public,),
                     private_data=(private_snapshot(e.state, "A"),))
    assert policy.decide(view, context(2)) == []



def test_diagnostics_define_empty_and_constant_series_without_nan():
    from quorum.packs.market.diagnostics import measure
    e = build_engine(config([{"actor_id": "A", "policy": "market_maker",
                             "params": {"skew_ticks": 0}}]))
    assert e.run().status == "completed"
    result = measure(e.state, e.events)
    values = result["assets"]["ACME"]
    assert values["mean_quoted_spread_minor"] == 20
    assert values["mean_displayed_depth"] == 2
    assert values["turnover"] == 0 and values["no_trade_fraction"] == 1
    assert values["absolute_return_lag1_correlation"] is None
    assert sum(values["inventory"].values()) == 20
    assert values["mean_signed_trade_to_trade_impact_minor"] is None
    assert result["default_frequency"] == 0


def test_sensitivity_reports_all_factors_and_refuses_overwrite(tmp_path):
    import json

    from quorum.runner import sensitivity_config
    cfg = config([{"actor_id": "A", "policy": "market_maker"},
                  {"actor_id": "B", "policy": "noise"}], end=20)
    path = tmp_path/"sweep"
    report = sensitivity_config(cfg, path)
    assert report.exists()
    rows = json.loads((path/"sensitivity.json").read_text(encoding="utf-8"))
    assert {v["variant"] for v in rows} == {"baseline", "depth", "noise", "latency", "fees", "fundamental_shock"}
    assert all(v["status"] == "completed" for v in rows)
    with pytest.raises(FileExistsError):
        sensitivity_config(cfg, path)



@pytest.mark.parametrize("missing", ["provider", "model"])
def test_live_model_requires_explicit_provider_and_model(missing):
    settings = {"live": True, "provider": "test", "model": "explicit", "endpoint": "https://example.invalid/api"}
    del settings[missing]
    with pytest.raises(ValueError, match="explicitly"):
        MarketModelConfig.model_validate(settings)


def test_reentry_respects_actor_gateway_override():
    from quorum.packs.market.types import Reenter
    e = build_engine(config([{"actor_id": "A", "policy": "idle", "latency_us": 9}], latency=5))
    initial = e.scheduler.schedule(ScheduledRequest(due_time_us=0, phase=Phase.ACTION,
        actor_id="A", kind="market.submit", payload=Submit(symbol="ACME", side="buy", quantity=1, price=9900)))
    e.scheduler.schedule(ScheduledRequest(due_time_us=10, phase=Phase.ACTION, actor_id="A",
        kind="market.reenter", payload=Reenter(cancel_order_id=initial.command_id,
            order=Submit(symbol="ACME", side="buy", quantity=1, price=9800))))
    assert e.run().status == "completed"
    child = next(c for c in e.commits if c.command.client_action_id and c.command.client_action_id.endswith(":reentry"))
    assert child.command.due_time_us == 24 and child.outcome.accepted



def test_liquidity_withdrawal_has_measured_depth_drop_and_recovery():
    from quorum.packs.market.diagnostics import measure
    from quorum.packs.market.types import Cancel
    e = build_engine(config())
    for side, price in [("buy", 9990), ("sell", 10010)]:
        first = e.scheduler.schedule(ScheduledRequest(due_time_us=0, phase=Phase.ACTION,
            actor_id="A", kind="market.submit", payload=Submit(symbol="ACME", side=side, price=price, quantity=1)))
        e.scheduler.schedule(ScheduledRequest(due_time_us=11, phase=Phase.ACTION, actor_id="A",
            kind="market.cancel", payload=Cancel(order_id=first.command_id)))
        e.scheduler.schedule(ScheduledRequest(due_time_us=22, phase=Phase.ACTION, actor_id="A",
            kind="market.submit", payload=Submit(symbol="ACME", side=side, price=price, quantity=1)))
    assert e.run().status == "completed"
    recovery = measure(e.state, e.events)["assets"]["ACME"]["depth_drop_recovery"]
    assert recovery == [{"time_us": 19, "baseline_depth": 2.0, "recovery_us": 10, "censored": False}]

