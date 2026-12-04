"""Reconstruction of the described cfsim policy, using Quorum observations and execution."""
from dataclasses import replace
from random import Random

from quorum.packs.market.types import OwnOrder, PortfolioSnapshot, PublicSnapshot, Submit


def decisions(public: PublicSnapshot, private: PortfolioSnapshot, quantity: int,
              max_actions: int, rng: Random) -> list[Submit]:
    """Take the highest estimated gain; otherwise quote halfway to the last price."""
    result: list[Submit] = []
    used: set[str] = set()
    for _ in range(max_actions):
        active = [o for o in private.orders if o.status in {"open", "pending", "dormant"}]
        if len(active) >= getattr(private, "max_open_orders", 100):
            break
        cash = max(0, private.account.cash - private.account.reserved_cash)
        takes: list[tuple[int, Submit]] = []
        quotes: list[Submit] = []
        for asset in public.assets:
            if asset.asset_id in used or asset.phase != "continuous":
                continue
            value = next(v for v in private.values if v.symbol == asset.asset_id)
            position = next(p for p in private.account.positions if p.symbol == asset.asset_id)
            own = [o for o in active if o.asset_id == asset.asset_id]
            pending = sum(o.remaining for o in own if o.side == "buy")
            bounds = next(((lo, hi) for symbol, lo, hi in getattr(private, "price_bounds", ())
                           if symbol == asset.asset_id), (asset.tick_size, 10**18))
            for side, levels, capacity, marginal in (
                ("buy", asset.asks, value.max_shares - position.quantity - pending,
                 value.intercept_minor - value.slope_minor * (position.quantity + pending)),
                ("sell", asset.bids, position.quantity - position.reserved,
                 value.intercept_minor - value.slope_minor * (position.quantity - position.reserved - 1)),
            ):
                capacity = min(quantity, capacity, getattr(private, "max_order_quantity", quantity))
                capacity = max(0, capacity // asset.lot_size * asset.lot_size)

                def allowed(price: int) -> bool:
                    return bounds[0] <= price <= bounds[1] and not any(
                        o.side != side and (o.price <= price if side == "buy" else o.price >= price)
                        for o in own)

                for level in levels:
                    if not allowed(level.price):
                        continue
                    limit = min(capacity, level.quantity, cash // level.price if side == "buy" else capacity)
                    for size in range(asset.lot_size, limit + 1, asset.lot_size):
                        first = marginal - level.price if side == "buy" else level.price - marginal
                        if first - value.slope_minor * (size - 1) <= 0:
                            break
                        gain = first * size - value.slope_minor * size * (size - 1) // 2
                        takes.append((gain, Submit(symbol=asset.ticker, side=side, quantity=size,
                                                   price=level.price, time_in_force="IOC")))
                for size in range(capacity, 0, -asset.lot_size):
                    worst = marginal + (-1 if side == "buy" else 1) * value.slope_minor * (size - 1)
                    price = (worst + asset.last_price) // 2
                    price = (price // asset.tick_size if side == "buy" else
                             (price + asset.tick_size - 1) // asset.tick_size) * asset.tick_size
                    if (allowed(price) and (price < worst if side == "buy" else price > worst)
                            and (side == "sell" or price * size <= cash)):
                        quotes.append(Submit(symbol=asset.ticker, side=side, quantity=size, price=price))
                        break
        if takes:
            best = max(gain for gain, _ in takes)
            action = rng.choice([action for gain, action in takes if gain == best])
        elif quotes:
            action = rng.choice(quotes)
        else:
            break
        result.append(action)
        symbol = next(a.asset_id for a in public.assets if a.ticker == action.symbol)
        used.add(symbol)
        # Reserve proposed commitments without pretending a fill has occurred.
        account = private.account
        if action.side == "buy":
            account = replace(account, reserved_cash=account.reserved_cash + action.price * action.quantity)
        else:
            account = replace(account, positions=tuple(replace(p, reserved=p.reserved + action.quantity)
                if p.symbol == symbol else p for p in account.positions))
        order = OwnOrder(order_id=f"proposed:{len(result)}", client_action_id=None, asset_id=symbol,
            side=action.side, price=action.price, remaining=action.quantity, filled_quantity=0,
            status="pending", order_type="limit", time_in_force=action.time_in_force)
        private = replace(private, account=account, orders=private.orders + (order,))
    return result
