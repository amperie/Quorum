import pytest
from test_matching import engine, run, schedule, submit

from quorum.core.contracts import Phase, ScheduledRequest
from quorum.packs.market.types import Cancel, StatusChange, Submit


def change(e, phase, time):
    return e.scheduler.schedule(ScheduledRequest(due_time_us=time, phase=Phase.SESSION,
        kind="market.status", payload=StatusChange(symbol="ACME", phase=phase)))


def preopen():
    return engine(calendar={"mode": "sessions"})


def test_opening_uniform_price_golden():
    e = preopen()
    submit(e, "A", "buy", 5, 10100)
    submit(e, "B", "sell", 5, 9900)
    change(e, "continuous", 10)
    state = run(e)
    assert [(t.quantity, t.price, t.time_us) for t in state.trades] == [(5, 10000, 10)]
    outcomes = [v.payload for v in e.events if v.kind == "market.auction"]
    assert outcomes[0].price == 10000 and outcomes[0].volume == 5


def test_auction_minimum_imbalance_precedes_reference_distance():
    e = preopen()
    submit(e, "A", "buy", 5, 10100)
    submit(e, "B", "sell", 5, 9900)
    submit(e, "C", "buy", 5, 10000)
    change(e, "continuous", 10)
    state = run(e)
    assert [(t.quantity, t.price) for t in state.trades] == [(5, 10001)]


def test_auction_self_cross_removes_newer_before_volume_estimation():
    e = preopen()
    old = submit(e, "A", "buy", 5, 10100)
    new = submit(e, "A", "sell", 5, 9900)
    submit(e, "B", "sell", 2, 9900)
    change(e, "continuous", 10)
    state = run(e)
    assert [(t.quantity, t.buyer, t.seller) for t in state.trades] == [(2, "A", "B")]
    assert next(o for o in state.orders if o.order_id == new.command_id).status == "cancelled"
    assert next(o for o in state.orders if o.order_id == old.command_id).remaining == 3
    event = next(v.payload for v in e.events if v.kind == "market.auction")
    assert event.self_cross_cancellations == (new.command_id,)


def test_no_uncross_preserves_reference_and_resting_orders():
    e = preopen()
    submit(e, "A", "buy", 1, 9900)
    submit(e, "B", "sell", 1, 10100)
    change(e, "continuous", 10)
    state = run(e)
    assert not state.trades and state.statuses[0].reference_price == 10000
    event = next(v.payload for v in e.events if v.kind == "market.auction")
    assert event.price is None and event.volume == 0


def test_day_expiry_gtc_persistence_and_closed_order_rejection():
    e = engine()
    submit(e, "A", "buy", 2, 9900, "DAY")
    submit(e, "B", "buy", 2, 9800, "GTC")
    change(e, "closing_auction", 10)
    change(e, "closed", 20)
    submit(e, "C", "sell", 1, 10000, time=21)
    state = run(e)
    assert state.orders[0].status == "expired" and state.orders[1].status == "open"
    assert state.accounts[0].reserved_cash == 0
    assert len(state.orders) == 2


@pytest.mark.parametrize("tif,kind", [("IOC", "limit"), ("FOK", "limit"), ("IOC", "market")])
def test_collection_rejects_immediate_orders(tif, kind):
    e = preopen()
    submit(e, "A", "buy", 1, 0 if kind == "market" else 10000, tif, kind)
    assert run(e).orders == ()


def test_halt_rejects_new_orders_allows_cancel_and_reopens_via_auction():
    e = preopen()
    submit(e, "A", "buy", 5, 10100)
    submit(e, "B", "sell", 5, 9900)
    cancel = submit(e, "C", "sell", 2, 10200)
    change(e, "halted", 2)
    submit(e, "D", "buy", 1, time=3)
    schedule(e, "C", Cancel(order_id=cancel.command_id), time=3)
    change(e, "reopen", 4)
    state = run(e)
    assert [(t.quantity, t.price, t.time_us) for t in state.trades] == [(5, 10000, 4)]
    assert state.statuses[0].phase == "continuous"
    assert state.orders[2].status == "cancelled"
    assert len(state.orders) == 3


@pytest.mark.parametrize("tif,volume", [("GTC", 2), ("IOC", 2), ("FOK", 0)])
def test_hard_collar_prevents_next_fill_and_fok_partial_execution(tif, volume):
    e = engine()
    submit(e, "A", "sell", 2, 10000)
    submit(e, "B", "sell", 2, 13000)
    submit(e, "C", "buy", 4, 14000, tif)
    state = run(e)
    assert sum(t.quantity for t in state.trades) == volume
    assert state.statuses[0].phase == "halted"
    assert state.orders[1].remaining == 2
    assert all(t.price <= 12000 for t in state.trades)


def stop_engine(cancel=False):
    e = engine(latency=10)
    submit(e, "D", "sell", 2, 10100)
    stop = schedule(e, "C", Submit(symbol="ACME", side="buy", price=11000, quantity=1,
                    order_type="stop_limit", stop_price=10050))
    submit(e, "A", "sell", 1, 10050, time=1)
    submit(e, "B", "buy", 1, 10050, time=2)
    if cancel:
        schedule(e, "C", Cancel(order_id=stop.command_id), time=5)
    return e


def test_stop_triggers_on_trade_and_waits_gateway_latency():
    e = stop_engine()
    state = run(e)
    assert [(t.buyer, t.price, t.time_us) for t in state.trades] == [("B", 10050, 2), ("C", 10100, 12)]
    trigger = [v for v in e.events if v.kind == "market.stop_triggered"]
    assert len(trigger) == 1 and trigger[0].time_us == 2


def test_stop_can_cancel_while_activation_pending():
    state = run(stop_engine(cancel=True))
    assert len(state.trades) == 1 and state.trades[0].buyer == "B"
    assert next(o for o in state.orders if o.account_id == "C").status == "cancelled"


def test_quotes_alone_do_not_trigger_stop():
    e = engine()
    schedule(e, "C", Submit(symbol="ACME", side="buy", price=11000, quantity=1,
                           order_type="stop_limit", stop_price=10050))
    submit(e, "A", "sell", 2, 10100)
    state = run(e)
    assert not state.trades and state.orders[0].status == "dormant"


def test_post_only_rejects_marketable_order_but_accepts_passive():
    e = engine()
    submit(e, "A", "sell", 2, 10000)
    for price in [10000, 9999]:
        schedule(e, "C", Submit(symbol="ACME", side="buy", price=price, quantity=1, post_only=True))
    state = run(e)
    assert not state.trades and len(state.orders) == 2
    assert state.orders[-1].price == 9999


def test_priority_uses_actual_arrival_not_initial_scheduling_sequence():
    e = engine()
    submit(e, "A", "sell", 2, time=10)  # Enqueued first, arrives later.
    submit(e, "B", "sell", 2, time=1)
    submit(e, "C", "buy", 1, time=20)
    assert run(e).trades[0].seller == "B"


def test_real_calendar_multiple_sessions_and_no_silent_halt_reopening():
    e = engine(calendar={"mode": "sessions", "session_length_us": 100,
        "opening_auction_us": 10, "closing_auction_us": 10, "closed_us": 20}, end_time=239)
    submit(e, "A", "sell", 2, 9900, time=1)
    submit(e, "B", "buy", 2, 10100, time=2)
    submit(e, "C", "buy", 1, 9700, "DAY", time=15)
    submit(e, "D", "buy", 1, 9800, "GTC", time=15)
    change(e, "halted", 110)
    state = run(e)
    assert [(t.quantity, t.price, t.time_us) for t in state.trades] == [(2, 10000, 10)]
    assert next(o for o in state.orders if o.account_id == "C").status == "expired"
    assert next(o for o in state.orders if o.account_id == "D").status == "open"
    assert state.statuses[0].phase == "halted"


def test_self_trade_does_not_trigger_execution_collar_halt():
    e = engine()
    submit(e, "A", "sell", 1, 13000)
    submit(e, "A", "buy", 1, 14000)
    state = run(e)
    assert not state.trades and state.statuses[0].phase == "continuous"
    assert state.orders[-1].status == "cancelled"


def test_invalid_session_transition_and_actor_status_injection_rejected():
    e = engine()
    change(e, "reopen", 1)
    e.scheduler.schedule(ScheduledRequest(due_time_us=2, phase=Phase.ACTION, actor_id="A",
        kind="market.status", payload=StatusChange(symbol="ACME", phase="halted")))
    assert run(e).statuses[0].phase == "continuous"
    assert len([v for v in e.events if v.kind == "rejected"]) == 2


def test_stop_market_activation_and_halt_before_activation():
    for halt in [False, True]:
        e = engine(latency=10)
        submit(e, "D", "sell", 2, 10100)
        schedule(e, "C", Submit(symbol="ACME", side="buy", price=0, quantity=1,
                               order_type="stop_market", stop_price=10050))
        submit(e, "A", "sell", 1, 10050, time=1)
        submit(e, "B", "buy", 1, 10050, time=2)
        if halt:
            change(e, "halted", 5)
        state = run(e)
        assert len(state.trades) == (1 if halt else 2)
        order = next(o for o in state.orders if o.account_id == "C")
        assert order.status == ("expired" if halt else "filled")
        assert state.accounts[2].reserved_cash == 0


def test_auction_price_score_lower_price_tie_break():
    from quorum.packs.market.auction import price_score
    from quorum.packs.market.types import Order
    orders = [Order(order_id="a", account_id="A", symbol="ACME", side="buy", price=10100,
                    remaining=5, priority=0),
              Order(order_id="b", account_id="B", symbol="ACME", side="sell", price=9900,
                    remaining=5, priority=1)]
    assert price_score(orders, 9999, 10000)[:3] == price_score(orders, 10001, 10000)[:3]
    assert min([10001, 9999], key=lambda p: price_score(orders, p, 10000)) == 9999


@pytest.mark.parametrize("seed", range(6))
def test_auction_breakpoints_match_independent_full_tick_grid(seed):
    import random
    rng = random.Random(seed)
    e = preopen()
    orders = [(actor, "buy" if actor in "AB" else "sell", rng.randint(1, 5), rng.randint(9990, 10010))
              for actor in "ABCD"]
    for actor, side, qty, price in orders:
        submit(e, actor, side, qty, price)
    def score(price):
        demand = sum(q for _, side, q, p in orders if side == "buy" and p >= price)
        supply = sum(q for _, side, q, p in orders if side == "sell" and p <= price)
        return (-min(demand, supply), abs(demand-supply), abs(price-10000), price)
    expected = min(range(8000, 12001), key=score)
    change(e, "continuous", 10)
    run(e)
    result = next(v.payload for v in e.events if v.kind == "market.auction")
    volume = -score(expected)[0]
    assert result.volume == volume
    assert result.price == (expected if volume else None)
