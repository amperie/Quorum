"""Cash risk and atomic residual-order reservations."""
from dataclasses import replace
from typing import cast

from quorum.core.contracts import CommandEnvelope
from quorum.packs.market.accounting import update_accounts
from quorum.packs.market.types import (
    Account,
    Cancel,
    MarketState,
    Order,
    OrderOutcome,
    Replace,
    Submit,
)


def reserved_accounts(accounts: tuple[Account, ...], orders: tuple[Order, ...]) -> tuple[Account, ...]:
    active = tuple(o for o in orders if o.status == "open")
    return tuple(replace(a,
        reserved_cash=sum(o.remaining * o.price for o in active if o.account_id == a.account_id and o.side == "buy"),
        positions=tuple(replace(p, reserved=sum(o.remaining for o in active
            if o.account_id == a.account_id and o.side == "sell" and o.symbol == p.symbol))
            for p in a.positions)) for a in accounts)


def reserve(state: MarketState, orders: tuple[Order, ...], transaction_id: str) -> MarketState:
    accounts = reserved_accounts(state.accounts, orders)
    return replace(update_accounts(state, accounts, transaction_id), orders=orders)


def check_order(state: MarketState, order: Order) -> None:
    instrument = next((i for i in state.setup.instruments if i.symbol == order.symbol), None)
    if instrument is None:
        raise ValueError("unknown_symbol")
    if order.remaining <= 0 or order.remaining > state.setup.max_order_quantity or order.remaining % instrument.lot_size:
        raise ValueError("invalid_quantity")
    if order.price <= 0 or order.price % instrument.tick_size:
        raise ValueError("invalid_price")
    if order.side not in {"buy", "sell"}:
        raise ValueError("invalid_side")
    if (order.order_type not in {"limit", "market"} or order.time_in_force not in {"GTC", "DAY", "IOC", "FOK"}
            or order.order_type == "market" and order.time_in_force != "IOC"):
        raise ValueError("unsupported_order_type")


def apply(state: MarketState, command: CommandEnvelope) -> tuple[MarketState, OrderOutcome]:
    if command.actor_id not in {a.account_id for a in state.accounts}:
        raise ValueError("unknown_account")
    if command.kind == "market.submit":
        request = cast(Submit, command.payload)
        if any(o.order_id == command.command_id for o in state.orders):
            raise ValueError("duplicate_order")
        order = Order(order_id=command.command_id, account_id=command.actor_id,
            symbol=request.symbol, side=request.side, price=request.price, remaining=request.quantity,
            priority=command.sequence, order_type=request.order_type, time_in_force=request.time_in_force)
        if request.order_type == "market":
            from quorum.packs.market.book import reference
            if request.price != 0:
                raise ValueError("market_price_must_be_zero")
            instrument = next((i for i in state.setup.instruments if i.symbol == request.symbol), None)
            if instrument is None:
                raise ValueError("unknown_symbol")
            ref, tick = reference(state, request.symbol), instrument.tick_size
            if ref <= 0:
                raise ValueError("no_safe_reference")
            rate = 10000 + state.setup.protection_bps if order.side == "buy" else 10000 - state.setup.protection_bps
            price = (ref * rate // (10000 * tick) * tick if order.side == "buy" else
                     (ref * rate + 10000 * tick - 1) // (10000 * tick) * tick)
            order = replace(order, price=price)
        check_order(state, order)
        if sum(o.account_id == order.account_id and o.status == "open" for o in state.orders) >= state.setup.max_open_orders:
            raise ValueError("too_many_orders")
        return reserve(state, state.orders + (order,), command.command_id), OrderOutcome(order=order, reason="accepted")
    request_change = cast(Cancel | Replace, command.payload)
    old = next((o for o in state.orders if o.order_id == request_change.order_id), None)
    if old is None or old.account_id != command.actor_id:
        raise ValueError("unknown_owned_order")
    if old.status != "open":
        if isinstance(request_change, Cancel):
            return state, OrderOutcome(order=old, reason="already_terminal")
        raise ValueError("terminal_order")
    if isinstance(request_change, Cancel):
        new = replace(old, remaining=0, status="cancelled")
        reason = "cancelled"
    else:
        new = replace(old, price=request_change.price, remaining=request_change.quantity,
            priority=(old.priority if request_change.price == old.price and request_change.quantity <= old.remaining
                      else command.sequence))
        check_order(state, new)
        reason = "replaced"
    orders = tuple(new if o.order_id == old.order_id else o for o in state.orders)
    return reserve(state, orders, command.command_id), OrderOutcome(order=new, reason=reason)


def assert_reservations(state: MarketState) -> None:
    ids = [o.order_id for o in state.orders]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate order ID")
    for a in state.accounts:
        if sum(o.status == "open" and o.account_id == a.account_id for o in state.orders) > state.setup.max_open_orders:
            raise ValueError("too many open orders")
    for o in state.orders:
        if o.account_id not in {a.account_id for a in state.accounts}:
            raise ValueError("unknown order owner")
        if o.status == "open":
            check_order(state, o)
        elif o.remaining != 0 or o.status not in {"cancelled", "filled", "expired"}:
            raise ValueError("invalid terminal order")
    if reserved_accounts(state.accounts, state.orders) != state.accounts:
        raise ValueError("order reservations do not reconcile")
