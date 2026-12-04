"""Cash risk and atomic residual-order reservations."""
from dataclasses import replace
from typing import cast

from quorum.core.contracts import CommandEnvelope
from quorum.packs.market.accounting import update_accounts
from quorum.packs.market.controls import status
from quorum.packs.market.types import (
    Account,
    Cancel,
    MarketState,
    Order,
    OrderOutcome,
    PortfolioState,
    PrivateValueSetup,
    Replace,
    Submit,
)


def reserved_accounts(accounts: tuple[Account, ...], orders: tuple[Order, ...], fee_bps: int = 0) -> tuple[Account, ...]:
    active = tuple(o for o in orders if o.status in {"open", "dormant", "pending"})
    return tuple(replace(a,
        reserved_cash=a.cash_payable + sum(o.remaining * (o.price + (o.price * fee_bps + 9999) // 10000) for o in active if o.account_id == a.account_id and o.side == "buy"),
        positions=tuple(replace(p, reserved=p.payable + sum(o.remaining for o in active
            if o.account_id == a.account_id and o.side == "sell" and o.symbol == p.symbol))
            for p in a.positions)) for a in accounts)



def max_fee(state: MarketState) -> int:
    fees = state.setup.clearing
    return max(fees.maker_fee_bps, fees.taker_fee_bps, fees.auction_fee_bps)

def reserve(state: MarketState, orders: tuple[Order, ...], transaction_id: str,
            accounts: tuple[Account, ...] | None = None, *, allow_default: bool = False) -> MarketState:
    if state.setup.margin.enabled:
        from quorum.packs.market import margin
        return margin.reserve(state, orders, transaction_id, accounts, allow_default=allow_default)
    accounts = reserved_accounts(state.accounts if accounts is None else accounts, orders, max_fee(state))
    return replace(update_accounts(state, accounts, transaction_id), orders=orders)


def check_order(state: MarketState, order: Order) -> None:
    instrument = next((i for i in state.instruments if i.symbol == order.symbol), None)
    if instrument is None:
        raise ValueError("unknown_symbol")
    if order.remaining <= 0 or order.remaining > state.setup.max_order_quantity or order.remaining % instrument.lot_size:
        raise ValueError("invalid_quantity")
    if order.price <= 0 or order.price % instrument.tick_size:
        raise ValueError("invalid_price")
    if state.setup.reject_outside_collar:
        from quorum.packs.market.controls import allowed
        if not allowed(state, order.symbol, order.price):
            raise ValueError("price_outside_collar")
    if order.side not in {"buy", "sell"}:
        raise ValueError("invalid_side")
    if isinstance(state, PortfolioState) and order.side == "buy":
        value = next(v for v in state.values if (v.account_id, v.symbol) == (order.account_id, order.symbol))
        account = next(a for a in state.accounts if a.account_id == order.account_id)
        position = next(p for p in account.positions if p.symbol == order.symbol)
        pending = sum(o.remaining for o in state.orders if o.order_id != order.order_id and
            (o.account_id, o.symbol, o.side) == (order.account_id, order.symbol, "buy") and o.status in {"open", "dormant", "pending"})
        if position.quantity + position.receivable + pending + order.remaining > value.max_shares:
            raise ValueError("portfolio_position_limit")
    if isinstance(state.setup, PrivateValueSetup):
        schedule = next((v for v in state.setup.private_values if
            (v.account_id, v.symbol, v.side) == (order.account_id, order.symbol, order.side)), None)
        if schedule is None:
            raise ValueError("no_private_value_schedule_for_side")
        filled = sum(t.quantity for t in state.trades if t.symbol == order.symbol and
                     (t.buyer if order.side == "buy" else t.seller) == order.account_id)
        reserved = sum(o.remaining for o in state.orders if o.order_id != order.order_id and
                       (o.account_id, o.symbol, o.side) == (order.account_id, order.symbol, order.side)
                       and o.status in {"open", "dormant", "pending"})
        if filled + reserved + order.remaining > len(schedule.values_minor) * instrument.lot_size:
            raise ValueError("private_value_capacity_exceeded")
    if (order.order_type not in {"limit", "market", "stop_limit", "stop_market"} or order.time_in_force not in {"GTC", "DAY", "IOC", "FOK"}
            or order.order_type == "market" and order.time_in_force != "IOC"):
        raise ValueError("unsupported_order_type")

    if order.order_type.startswith("stop_") and order.time_in_force not in {"GTC", "DAY"}:
        raise ValueError("stop_requires_day_or_gtc")
    if order.order_type.startswith("stop_") and (order.stop_price <= 0 or order.stop_price % instrument.tick_size):
        raise ValueError("invalid_stop_price")
    if order.post_only and order.order_type != "limit":
        raise ValueError("post_only_requires_limit")


def protection_price(state: MarketState, symbol: str, side: str) -> int:
    from quorum.packs.market.book import reference
    instrument = next((i for i in state.instruments if i.symbol == symbol), None)
    if instrument is None:
        raise ValueError("unknown_symbol")
    ref, tick = reference(state, symbol), instrument.tick_size
    if ref <= 0:
        raise ValueError("no_safe_reference")
    rate = 10000 + state.setup.protection_bps if side == "buy" else 10000 - state.setup.protection_bps
    return (ref * rate // (10000 * tick) * tick if side == "buy" else
            (ref * rate + 10000 * tick - 1) // (10000 * tick) * tick)


def check_session(state: MarketState, order: Order) -> None:
    from quorum.packs.market.book import candidates
    phase = status(state, order.symbol).phase
    if phase in {"closed", "halted", "delisted"}:
        raise ValueError("market_not_open")
    if phase != "continuous" and (order.order_type != "limit" or order.time_in_force not in {"GTC", "DAY"} or order.post_only):
        raise ValueError("auction_requires_resting_limit")
    if order.post_only and candidates(state, order):
        raise ValueError("post_only_would_trade")


def apply(state: MarketState, command: CommandEnvelope, *, liquidation: bool = False) -> tuple[MarketState, OrderOutcome]:
    if command.actor_id not in {a.account_id for a in state.accounts}:
        raise ValueError("unknown_account")
    from quorum.packs.market import margin
    account = next(a for a in state.accounts if a.account_id == command.actor_id)
    if account.account_status != "active" and command.kind != "market.cancel" and not liquidation:
        raise ValueError("account_restricted")
    if command.kind == "market.submit":
        request = cast(Submit, command.payload)
        if any(o.order_id == command.command_id for o in state.orders):
            raise ValueError("duplicate_order")
        instrument = next((i for i in state.instruments if (i.ticker or i.symbol) == request.symbol), None)
        if instrument is None:
            raise ValueError("unknown_symbol")
        order = Order(order_id=command.command_id, account_id=command.actor_id,
            symbol=instrument.symbol, side=request.side, price=request.price, remaining=request.quantity,
            priority=command.sequence, arrival_time_us=command.due_time_us,
            original_quantity=request.quantity, authorized_quantity=request.quantity, client_action_id=command.client_action_id,
            order_type=request.order_type, time_in_force=request.time_in_force,
            stop_price=request.stop_price, post_only=request.post_only,
            status="dormant" if request.order_type.startswith("stop_") else "open")
        if request.order_type in {"market", "stop_market"}:
            if request.price != 0:
                raise ValueError("market_price_must_be_zero")
            order = replace(order, price=protection_price(state, instrument.symbol, request.side))
        check_order(state, order)
        check_session(state, order)
        if sum(o.account_id == order.account_id and o.status in {"open", "dormant", "pending"} for o in state.orders) >= state.setup.max_open_orders:
            raise ValueError("too_many_orders")
        if state.setup.margin.enabled:
            state, order = margin.locate(state, order, command.command_id)
        updated = reserve(state, state.orders + (order,), command.command_id)
        if not liquidation:
            margin.initial_check(updated, order.account_id)
        return updated, OrderOutcome(order=order, reason="accepted")
    request_change = cast(Cancel | Replace, command.payload)
    old = next((o for o in state.orders if o.order_id == request_change.order_id), None)
    if old is None or old.account_id != command.actor_id:
        raise ValueError("unknown_owned_order")
    if old.status not in {"open", "dormant", "pending"}:
        if isinstance(request_change, Cancel):
            return state, OrderOutcome(order=old, reason="already_terminal")
        raise ValueError("terminal_order")
    if isinstance(request_change, Cancel):
        new = replace(old, remaining=0, borrowed_remaining=0, status="cancelled")
        reason = "cancelled"
    else:
        if old.status == "pending":
            raise ValueError("stop_activation_pending")
        new = replace(old, authorized_quantity=old.filled_quantity + request_change.quantity, arrival_time_us=(old.arrival_time_us if request_change.price == old.price and
                      request_change.quantity <= old.remaining else command.due_time_us), price=request_change.price, remaining=request_change.quantity,
            priority=(old.priority if request_change.price == old.price and request_change.quantity <= old.remaining
                      else command.sequence))
        check_order(state, new)
        check_session(state, new)
        reason = "replaced"
        if state.setup.margin.enabled and new.side == "sell":
            temporary = tuple(replace(o, status="cancelled", remaining=0, borrowed_remaining=0)
                              if o.order_id == old.order_id else o for o in state.orders)
            state = reserve(state, temporary, command.command_id + ":release")
            state, new = margin.locate(state, replace(new, borrowed_remaining=0), command.command_id)
    orders = tuple(new if o.order_id == old.order_id else o for o in state.orders)
    updated = reserve(state, orders, command.command_id, allow_default=reason == "cancelled")
    if reason == "replaced" and not liquidation:
        margin.initial_check(updated, new.account_id)
    return updated, OrderOutcome(order=new, reason=reason)


def assert_reservations(state: MarketState) -> None:
    from collections import Counter
    ids = [o.order_id for o in state.orders]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate order ID")
    owners = {a.account_id for a in state.accounts}
    open_counts = Counter(o.account_id for o in state.orders if o.status in {"open", "dormant", "pending"})
    fills: Counter[str] = Counter()
    for trade in state.trades:
        for order_id in {trade.buy_order_id, trade.sell_order_id}:
            fills[order_id] += trade.quantity
    for a in state.accounts:
        if open_counts[a.account_id] > state.setup.max_open_orders:
            raise ValueError("too many open orders")
    for o in state.orders:
        filled = fills[o.order_id]
        if o.original_quantity <= 0 or o.filled_quantity != filled or not 0 <= o.filled_quantity + o.remaining <= o.authorized_quantity:
            raise ValueError("order fill quantities do not reconcile")
        if o.account_id not in owners:
            raise ValueError("unknown order owner")
        if o.status in {"open", "dormant", "pending"}:
            check_order(state, o)
        elif o.remaining != 0 or o.status not in {"cancelled", "filled", "expired"}:
            raise ValueError("invalid terminal order")
    expected = reserved_accounts(state.accounts, state.orders, max_fee(state))
    expected = tuple(replace(a, reserved_cash=a.reserved_cash+a.collateral_cash) for a in expected)
    if expected != state.accounts:
        raise ValueError("order reservations do not reconcile")
