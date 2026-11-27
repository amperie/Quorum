"""Trade-triggered stops activate through the engine's arrival queue."""
from dataclasses import replace

from quorum.core.contracts import Phase, ScheduledRequest
from quorum.packs.market import book, broker, margin
from quorum.packs.market.controls import status
from quorum.packs.market.types import Activate, MarketState, OrderOutcome, Trade


def trigger(state: MarketState, trades: tuple[Trade, ...], time: int) -> tuple[MarketState, tuple[ScheduledRequest, ...]]:
    triggered = []
    for o in state.orders:
        if o.status == "dormant" and any(t.symbol == o.symbol and
            (t.price >= o.stop_price if o.side == "buy" else t.price <= o.stop_price) for t in trades):
            triggered.append(o.order_id)
    if not triggered:
        return state, ()
    state = replace(state, orders=tuple(replace(o, status="pending") if o.order_id in triggered else o for o in state.orders))
    requests = tuple(ScheduledRequest(due_time_us=time + state.setup.gateway_latency_us, phase=Phase.ACTION,
        kind="market.activate", payload=Activate(order_id=oid)) for oid in triggered)
    return state, requests


def activate(state: MarketState, order_id: str, time: int, command_id: str, sequence: int) -> tuple[MarketState, OrderOutcome]:
    old = next(o for o in state.orders if o.order_id == order_id)
    if old.status != "pending":
        return state, OrderOutcome(order=old, reason="activation_noop")
    if status(state, old.symbol).phase != "continuous":
        updated = book.terminal(state, order_id, "expired", command_id + ":closed")
        return updated, OrderOutcome(order=next(o for o in updated.orders if o.order_id == order_id), reason="activation_not_continuous")
    new = replace(old, status="open", order_type="market" if old.order_type == "stop_market" else "limit",
                  priority=sequence, arrival_time_us=time)
    if new.order_type == "market":
        new = replace(new, time_in_force="IOC", price=broker.protection_price(state, new.symbol, new.side))
    orders = tuple(new if o.order_id == order_id else o for o in state.orders)
    try:
        if next(a for a in state.accounts if a.account_id == old.account_id).account_status != "active":
            raise ValueError("account_restricted")
        candidate = broker.reserve(state, orders, command_id + ":reserve")
        margin.initial_check(candidate, old.account_id)
    except ValueError:
        state = book.terminal(state, order_id, "expired", command_id + ":risk")
        return state, OrderOutcome(order=next(o for o in state.orders if o.order_id == order_id), reason="activation_risk")
    state, reason = book.match(candidate, order_id, time, command_id)
    return state, OrderOutcome(order=next(o for o in state.orders if o.order_id == order_id), reason=reason)
