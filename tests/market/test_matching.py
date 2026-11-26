from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.packs.market.types import Cancel, Replace, Submit
from quorum.runner import build_engine


def engine(calendar=None, latency=0, end_time=None, clearing=None, corporate_actions=None):
    data = load_config(Path("configs/market/market_cash_single.yaml")).model_dump()
    data["scenario_params"]["instruments"][0]["issued_shares"] = 40
    data["scenario_params"]["accounts"] = [
        {"account_id": actor, "settled_cash": 1000000, "positions": {"ACME": 10}}
        for actor in "ABCD"
    ]
    if corporate_actions is not None:
        data["scenario_params"]["corporate_actions"] = corporate_actions
    if clearing is not None:
        data["scenario_params"]["clearing"] = clearing
    if calendar is not None:
        data["scenario_params"]["calendar"] = calendar
    data["scenario_params"]["broker"]["gateway_latency_us"] = latency
    if end_time is not None:
        data["engine"]["end_time_us"] = end_time
    return build_engine(RunConfig.model_validate(data))


def submit(e, actor, side, qty, price=10000, tif="GTC", kind="limit", time=0):
    return schedule(e, actor, Submit(symbol="ACME", side=side, quantity=qty, price=price,
                                    time_in_force=tif, order_type=kind), time)


def schedule(e, actor, payload, time=0):
    kind = {Submit: "market.submit", Cancel: "market.cancel", Replace: "market.replace"}[type(payload)]
    return e.scheduler.schedule(ScheduledRequest(actor_id=actor, due_time_us=time,
                                                phase=Phase.ACTION, kind=kind, payload=payload))


def run(e):
    result = e.run()
    assert result.status == "completed", result.error
    e.scenario.assert_invariants(e.state)
    return e.state


def test_price_time_golden_fixture():
    e = engine()
    a = submit(e, "A", "sell", 5)
    b = submit(e, "B", "sell", 7)
    submit(e, "C", "buy", 8, 10100)
    state = run(e)
    assert [(t.seller, t.quantity, t.price) for t in state.trades] == [("A", 5, 10000), ("B", 3, 10000)]
    assert [(o.order_id, o.remaining, o.status) for o in state.orders[:2]] == [
        (a.command_id, 0, "filled"), (b.command_id, 4, "open")]
    assert state.accounts[2].cash == 920000 and state.accounts[2].reserved_cash == 0
    assert state.accounts[1].positions[0].reserved == 4


def test_multilevel_price_walking_releases_improvement_and_residual():
    e = engine()
    submit(e, "A", "sell", 3, 9900)
    submit(e, "B", "sell", 2, 10100)
    submit(e, "C", "buy", 7, 10200)
    state = run(e)
    assert [(t.quantity, t.price) for t in state.trades] == [(3, 9900), (2, 10100)]
    assert state.accounts[2].cash == 950100
    assert state.accounts[2].reserved_cash == 20400
    assert state.orders[-1].remaining == 2


@pytest.mark.parametrize("tif,count,remaining,status", [
    ("FOK", 0, 0, "expired"), ("IOC", 1, 0, "expired"), ("GTC", 1, 2, "open"),
])
def test_insufficient_depth_order_types(tif, count, remaining, status):
    e = engine()
    submit(e, "A", "sell", 3)
    submit(e, "C", "buy", 5, tif=tif)
    state = run(e)
    assert len(state.trades) == count
    assert (state.orders[-1].remaining, state.orders[-1].status) == (remaining, status)
    if tif == "FOK":
        assert state.orders[0].remaining == 3 and state.accounts[2].cash == 1000000


def test_fok_executes_all_levels_atomically_when_available():
    e = engine()
    submit(e, "A", "sell", 3, 9900)
    submit(e, "B", "sell", 2)
    submit(e, "C", "buy", 5, tif="FOK")
    state = run(e)
    assert sum(t.quantity for t in state.trades) == 5
    assert state.orders[-1].status == "filled"


@pytest.mark.parametrize("tif,volume", [("GTC", 2), ("IOC", 2), ("FOK", 0)])
def test_self_trade_prevention_stops_at_own_order_without_skipping(tif, volume):
    e = engine()
    submit(e, "A", "sell", 2, 9900)
    submit(e, "C", "sell", 2)
    submit(e, "B", "sell", 5, 10100)
    submit(e, "C", "buy", 5, 10200, tif)
    state = run(e)
    assert sum(t.quantity for t in state.trades) == volume
    assert all(t.buyer != t.seller for t in state.trades)
    assert state.orders[1].remaining == 2 and state.orders[2].remaining == 5
    assert state.accounts[2].reserved_cash == 0


@pytest.mark.parametrize("new_price,new_qty,first_seller", [(10000, 2, "A"), (10000, 6, "B"), (10001, 2, "B")])
def test_replace_queue_priority(new_price, new_qty, first_seller):
    e = engine()
    a = submit(e, "A", "sell", 4)
    submit(e, "B", "sell", 4)
    schedule(e, "A", Replace(order_id=a.command_id, price=new_price, quantity=new_qty))
    submit(e, "C", "buy", 1, 10100)
    assert run(e).trades[0].seller == first_seller


@pytest.mark.parametrize("cancel_first", [True, False])
def test_cancel_fill_race_follows_arrival(cancel_first):
    e = engine()
    order = submit(e, "A", "sell", 4)
    if cancel_first:
        schedule(e, "A", Cancel(order_id=order.command_id))
    submit(e, "C", "buy", 4)
    if not cancel_first:
        schedule(e, "A", Cancel(order_id=order.command_id))
    state = run(e)
    assert sum(t.quantity for t in state.trades) == (0 if cancel_first else 4)
    assert state.accounts[0].positions[0].reserved == 0


def test_market_protection_partial_execution_and_never_rests():
    e = engine()
    submit(e, "A", "sell", 2, 10900)
    submit(e, "B", "sell", 2, 11100)
    submit(e, "C", "buy", 4, 0, "IOC", "market")
    state = run(e)
    assert [(t.quantity, t.price) for t in state.trades] == [(2, 10900)]
    assert state.orders[-1].status == "expired"
    assert state.accounts[2].cash == 978200 and state.accounts[2].reserved_cash == 0


def test_price_samples_carry_last_trade_and_count_no_trade_intervals():
    e = engine()
    submit(e, "A", "sell", 2, 9999)
    submit(e, "C", "buy", 2)
    state = run(e)
    assert [s.price for s in state.samples] == [9999] * 5
    assert [s.volume for s in state.samples] == [2, 0, 0, 0, 0]
    assert e.metrics_result.traded_volume == 2 and e.metrics_result.no_trade_samples == 4


def test_insufficient_risk_rejects_before_any_fill():
    e = engine()
    submit(e, "A", "sell", 10, 200000)
    submit(e, "C", "buy", 10, 200000, "FOK")
    state = run(e)
    assert state.trades == () and len(state.orders) == 1
    assert any(event.kind == "rejected" for event in e.events)


def test_fok_can_finish_before_own_resting_order():
    e = engine()
    submit(e, "A", "sell", 3, 9900)
    submit(e, "C", "sell", 3)
    submit(e, "C", "buy", 3, 10100, "FOK")
    state = run(e)
    assert len(state.trades) == 1 and state.trades[0].quantity == 3
    assert state.orders[1].remaining == 3


def test_sell_market_lower_protection_and_invalid_market_settings():
    e = engine()
    submit(e, "A", "buy", 2, 9100)
    submit(e, "B", "buy", 2, 8900)
    submit(e, "C", "sell", 4, 0, "IOC", "market")
    submit(e, "D", "buy", 1, 1, "IOC", "market")
    submit(e, "D", "buy", 1, 0, "GTC", "market")
    state = run(e)
    assert [(t.quantity, t.price) for t in state.trades] == [(2, 9100)]
    assert state.orders[-1].status == "expired"
    assert len([v for v in e.events if v.kind == "rejected"]) == 2


def test_matching_reset_replay_uses_identical_commits_without_network(tmp_path, monkeypatch):
    import socket

    from quorum.core.recording import RunRecorder
    from quorum.core.replay import replay_run
    monkeypatch.setattr(socket, "socket", lambda *args, **kwargs: pytest.fail("network"))
    def build(data, models):
        e = engine()
        submit(e, "A", "sell", 5)
        submit(e, "B", "sell", 7)
        submit(e, "C", "buy", 8, 10100)
        return e
    original = build({}, ())
    path = tmp_path / "golden"
    RunRecorder(path, original, {}).finish()
    replayed = replay_run(path, original.registry.codec, build)
    assert replayed.run() == original.run()
    assert replayed.commits == original.commits


def test_overfill_rejected_before_account_mutation():
    from quorum.packs.market.book import settle
    e = engine()
    submit(e, "A", "sell", 3, 10100)
    submit(e, "C", "buy", 2, 10000)
    state = run(e)
    with pytest.raises(ValueError, match="overfill"):
        settle(state, state.orders[1], state.orders[0], 3, 0, "bad")
    assert state.trades == ()
