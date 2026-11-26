"""Uniform-price uncrossing with self-cross removal before price selection."""
from dataclasses import replace

from quorum.packs.market import book
from quorum.packs.market.controls import bounds, status
from quorum.packs.market.types import MarketState, Order


def interest(state: MarketState, symbol: str) -> list[Order]:
    return [o for o in state.orders if o.symbol == symbol and o.status == "open"]



def price_score(orders: list[Order], price: int, reference: int) -> tuple[int, int, int, int]:
    buy = sum(o.remaining for o in orders if o.side == "buy" and o.price >= price)
    sell = sum(o.remaining for o in orders if o.side == "sell" and o.price <= price)
    return -min(buy, sell), abs(buy - sell), abs(price - reference), price

def uncross(state: MarketState, symbol: str, time_us: int, command_id: str) -> tuple[MarketState, tuple[str, ...]]:
    removed = []
    while True:
        orders = interest(state, symbol)
        crosses = [(b, s) for b in orders for s in orders if b.side == "buy" and s.side == "sell"
                   and b.account_id == s.account_id and b.price >= s.price]
        if not crosses:
            break
        b, s = min(crosses, key=lambda pair: (max((pair[0].arrival_time_us, pair[0].priority), (pair[1].arrival_time_us, pair[1].priority)),
                                             pair[0].order_id, pair[1].order_id))
        newer = b if (b.arrival_time_us, b.priority) > (s.arrival_time_us, s.priority) else s
        removed.append(newer.order_id)
        state = book.terminal(state, newer.order_id, "cancelled", command_id + ":self:" + str(len(removed)))
    orders = interest(state, symbol)
    low, high = bounds(state, symbol)
    ref = status(state, symbol).reference_price
    tick = next(i.tick_size for i in state.setup.instruments if i.symbol == symbol)
    # Demand/supply are constant between order-price breakpoints. Include both
    # sides of each breakpoint plus reference to cover every tie without a huge grid.
    prices = {low, high, min(high, max(low, ref))}
    for o in orders:
        prices.update(p for p in (o.price - tick, o.price, o.price + tick) if low <= p <= high)
    price = min(prices, key=lambda p: price_score(orders, p, ref))
    if price_score(orders, price, ref)[0] == 0:
        return state, tuple(removed)
    buys = sorted((o for o in orders if o.side == "buy" and o.price >= price), key=lambda o: (-o.price, o.arrival_time_us, o.priority))
    sells = sorted((o for o in orders if o.side == "sell" and o.price <= price), key=lambda o: (o.price, o.arrival_time_us, o.priority))
    for bid in buys:
        for ask in sells:
            b = next(o for o in state.orders if o.order_id == bid.order_id)
            s = next(o for o in state.orders if o.order_id == ask.order_id)
            if b.remaining and s.remaining:
                state = book.settle(state, b, s, min(b.remaining, s.remaining), time_us,
                                    command_id + ":auction:" + str(len(state.trades)), execution_price=price)
    state = replace(state, statuses=tuple(replace(s, reference_price=price) if s.symbol == symbol else s
                                         for s in state.statuses))
    return state, tuple(removed)
