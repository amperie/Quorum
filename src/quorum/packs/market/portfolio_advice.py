"""Optional arithmetic assistance, using only the agent's delivered snapshots."""
from typing import Any

from quorum.packs.market.types import Cancel, PortfolioSnapshot, PublicSnapshot, Replace, Submit


def summarize(public: PublicSnapshot, private: PortfolioSnapshot, quantity: int) -> list[dict[str, Any]]:
    quantity = min(quantity, getattr(private, 'max_order_quantity', quantity))
    positions = {p.symbol: p for p in private.account.positions}
    values = {v.symbol: v for v in private.values}
    orders = [o for o in private.orders if o.status in {"open", "pending", "dormant"}]
    result = []
    for asset in public.assets:
        v, p = values[asset.asset_id], positions[asset.asset_id]
        own = [o for o in orders if o.asset_id == asset.asset_id]
        pending = sum(o.remaining for o in own if o.side == 'buy')
        buy = v.intercept_minor-v.slope_minor*p.quantity
        sell = v.intercept_minor-v.slope_minor*(p.quantity-1)
        stale = [o.order_id for o in own if (o.side == 'buy' and o.price > buy-v.slope_minor*(o.remaining-1))
                 or (o.side == 'sell' and o.price < sell+v.slope_minor*(o.remaining-1))]
        result.append(dict(symbol=asset.ticker, next_buy_value_minor=buy, last_sell_value_minor=sell,
            buy_values_minor=[buy-v.slope_minor*i for i in range(min(quantity, max(0,v.max_shares-p.quantity)))],
            sell_values_minor=[sell+v.slope_minor*i for i in range(min(quantity,p.quantity))],
            buy_capacity=max(0, min(quantity, v.max_shares-p.quantity-pending))//asset.lot_size*asset.lot_size,
            sell_capacity=max(0, min(quantity, p.quantity-p.reserved))//asset.lot_size*asset.lot_size,
            unsafe_order_ids=stale, pending_buy_shares=pending,
            next_buy_value_after_open_buys_minor=buy-v.slope_minor*pending,
            buy_values_after_open_buys_minor=[buy-v.slope_minor*(pending+i)
                for i in range(min(quantity, max(0, v.max_shares-p.quantity-pending)))],
            value_basis="Current holdings; conditional values assume all open buys fill and no intervening sales"))
    return result


def decision(public: PublicSnapshot, private: PortfolioSnapshot, quantity: int, index: int) -> Cancel | Replace | Submit | None:
    """One action, same observations as models; no optimizer or other private values."""
    advice = summarize(public, private, quantity)
    own = [o for o in private.orders if o.status in {'open', 'pending', 'dormant'}]
    unsafe = {oid for row in advice for oid in row['unsafe_order_ids']}
    if unsafe:
        return Cancel(order_id=next(o.order_id for o in own if o.order_id in unsafe))
    cash = private.account.cash-private.account.reserved_cash
    candidates = []
    for asset, row in zip(public.assets, advice):
        if asset.phase != 'continuous':
            continue
        v = next(v for v in private.values if v.symbol == asset.asset_id)
        for side, levels, capacity, marginal in (
            ('buy', asset.asks, row['buy_capacity'], row['next_buy_value_minor']),
            ('sell', asset.bids, row['sell_capacity'], row['last_sell_value_minor'])):
            for level in levels:
                bounds = next(((low,high) for symbol,low,high in getattr(private,'price_bounds',()) if symbol==asset.asset_id),None)
                if bounds and not bounds[0] <= level.price <= bounds[1]:
                    continue
                available = level.quantity-sum(o.remaining for o in own if o.asset_id == asset.asset_id
                    and o.status == 'open' and o.side != side and o.price == level.price)
                size = min(capacity, available, cash//level.price if side == 'buy' else capacity)
                size = size//asset.lot_size*asset.lot_size
                while size > 0:
                    gain = ((marginal-level.price)*size if side == 'buy' else (level.price-marginal)*size)-v.slope_minor*size*(size-1)//2
                    if gain > 0:
                        candidates.append((gain, asset.asset_id, side, size, level.price))
                        break
                    size -= asset.lot_size
    if candidates and len(own) < getattr(private, 'max_open_orders', 100):
        _, symbol, side, size, price = max(candidates)
        return Submit(symbol=symbol, side=side, quantity=size, price=price, time_in_force='IOC')
    # Refresh one asset per turn; resting quotes reserve capacity explicitly.
    asset, row = list(zip(public.assets, advice))[index % len(advice)]
    if asset.phase != 'continuous':
        return None
    side = 'buy' if row['next_buy_value_minor'] > asset.last_price else 'sell'
    marginal = row['next_buy_value_minor'] if side == 'buy' else row['last_sell_value_minor']
    v = next(v for v in private.values if v.symbol == asset.asset_id)
    existing = next((o for o in own if o.asset_id == asset.asset_id and o.side == side), None)
    capacity = row['buy_capacity' if side == 'buy' else 'sell_capacity']
    if existing:
        capacity = min(quantity, capacity+existing.remaining)
    # Quote the next lot: insisting on a profitable full-size bundle can hide
    # smaller mutually beneficial trades when marginal values decline.
    size = asset.lot_size if capacity >= asset.lot_size else 0
    if not size:
        return Cancel(order_id=existing.order_id) if existing else None
    price = marginal + (-v.slope_minor*(size-1)-asset.tick_size if side == 'buy' else v.slope_minor*(size-1)+asset.tick_size)
    price = max(asset.tick_size, (price//asset.tick_size if side == 'buy' else (price+asset.tick_size-1)//asset.tick_size)*asset.tick_size)
    bounds = next(((low,high) for symbol,low,high in getattr(private,'price_bounds',()) if symbol==asset.asset_id),None)
    if bounds:
        price = max(bounds[0],min(bounds[1],price))
        if side == 'buy' and price >= marginal or side == 'sell' and price <= marginal:
            return None
    if side == 'buy':
        size = min(size, (cash+(existing.price*existing.remaining if existing else 0))//price)//asset.lot_size*asset.lot_size
    if not size:
        return None
    if existing:
        return Replace(order_id=existing.order_id, price=price, quantity=size) if (price,size)!=(existing.price,existing.remaining) else None
    if len(own) >= getattr(private, 'max_open_orders', 100):
        return Cancel(order_id=own[0].order_id)
    return Submit(symbol=asset.ticker, side=side, price=price, quantity=size)
