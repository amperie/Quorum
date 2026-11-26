"""Deterministic price-time matching; cash settlement is immediate until M4."""
from dataclasses import replace

from quorum.packs.market import clearing
from quorum.packs.market.broker import reserve
from quorum.packs.market.controls import allowed, set_status, status
from quorum.packs.market.types import MarketState, Order


def reference(state: MarketState, symbol: str) -> int:
    return next((t.price for t in reversed(state.trades) if t.symbol == symbol),
                next(i.reference_price for i in state.setup.instruments if i.symbol == symbol))


def candidates(state: MarketState, incoming: Order) -> list[Order]:
    return sorted((o for o in state.orders if o.status == "open" and o.order_id != incoming.order_id
                   and o.symbol == incoming.symbol and o.side != incoming.side
                   and (o.price <= incoming.price if incoming.side == "buy" else o.price >= incoming.price)),
                  key=lambda o: (o.price if incoming.side == "buy" else -o.price, o.arrival_time_us, o.priority))


def terminal(state: MarketState, order_id: str, status: str, transaction_id: str) -> MarketState:
    orders = tuple(replace(o, remaining=0, status=status) if o.order_id == order_id else o for o in state.orders)
    return reserve(state, orders, transaction_id)


def settle(state: MarketState, incoming: Order, resting: Order, quantity: int,
           time_us: int, trade_id: str, execution_price: int | None = None) -> MarketState:
    if quantity <= 0 or quantity > min(incoming.remaining, resting.remaining):
        raise ValueError("overfill")
    buyer, seller = (incoming, resting) if incoming.side == "buy" else (resting, incoming)
    if buyer.account_id == seller.account_id:
        raise ValueError("self trade")
    price = resting.price if execution_price is None else execution_price
    return clearing.execute(state, incoming, resting, quantity, time_us, trade_id, price,
                            auction=execution_price is not None)


def match(state: MarketState, order_id: str, time_us: int, command_id: str) -> tuple[MarketState, str]:
    incoming = next(o for o in state.orders if o.order_id == order_id)
    if incoming.status != "open" or status(state, incoming.symbol).phase != "continuous":
        return state, incoming.status
    resting_orders = candidates(state, incoming)
    if incoming.time_in_force == "FOK":
        available = 0
        for o in resting_orders:
            if o.account_id == incoming.account_id:
                break
            if not allowed(state, incoming.symbol, o.price):
                state = set_status(state, incoming.symbol, "halted")
                return terminal(state, order_id, "expired", command_id + ":collar"), "hard_collar_halt"
            available += o.remaining
            if available >= incoming.remaining:
                break
        if available < incoming.remaining:
            return terminal(state, order_id, "expired", command_id + ":fok"), "fok_unfilled"
    for resting in resting_orders:
        incoming = next(o for o in state.orders if o.order_id == order_id)
        if not incoming.remaining:
            break
        if incoming.account_id == resting.account_id:
            return terminal(state, order_id, "cancelled", command_id + ":self"), "self_trade_prevented"
        if not allowed(state, incoming.symbol, resting.price):
            state = set_status(state, incoming.symbol, "halted")
            if incoming.time_in_force == "IOC":
                state = terminal(state, order_id, "expired", command_id + ":collar")
            return state, "hard_collar_halt"
        state = settle(state, incoming, resting, min(incoming.remaining, resting.remaining),
                       time_us, command_id + ":fill:" + str(len(state.trades)))
    incoming = next(o for o in state.orders if o.order_id == order_id)
    if incoming.status == "open" and incoming.time_in_force in {"IOC", "FOK"}:
        return terminal(state, order_id, "expired", command_id + ":expiry"), "residual_expired"
    return state, incoming.status
