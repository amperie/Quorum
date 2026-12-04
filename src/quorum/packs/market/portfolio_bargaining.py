"""Optional bargaining presentation; derived only from delivered observations."""
from hashlib import sha256
from typing import Any

from quorum.packs.market.portfolio_advice import summarize
from quorum.packs.market.types import PortfolioSnapshot, PublicSnapshot


def opportunities(public: PublicSnapshot, private: PortfolioSnapshot, quantity: int) -> list[dict[str, Any]]:
    rows = summarize(public, private, quantity)
    cash = max(0, private.account.cash - private.account.reserved_cash)
    active = [o for o in private.orders if o.status in {"open", "pending", "dormant"}]
    for asset, row in zip(public.assets, rows):
        position = next(p for p in private.account.positions if p.symbol == asset.asset_id)
        value = next(v for v in private.values if v.symbol == asset.asset_id)
        row.update(best_bid_minor=asset.bids[0].price if asset.bids else None,
                   best_ask_minor=asset.asks[0].price if asset.asks else None)
        for side, levels, capacity, marginal in (
            ("buy", asset.asks, row["buy_capacity"], row["next_buy_value_after_open_buys_minor"]),
            ("sell", asset.bids, row["sell_capacity"], row["last_sell_value_minor"] + value.slope_minor * position.reserved),
        ):
            estimates = []
            if levels:
                quote = levels[0]
                other_quantity = max(0, quote.quantity - sum(o.remaining for o in active
                    if o.asset_id == asset.asset_id and o.status == "open"
                    and o.side != side and o.price == quote.price))
                capacity = min(capacity, other_quantity, cash // quote.price if side == "buy" else capacity)
                if len(active) >= getattr(private, "max_open_orders", 100):
                    capacity = 0
                bounds = next(((low, high) for symbol, low, high in getattr(private, "price_bounds", ())
                               if symbol == asset.asset_id), None)
                if bounds and not bounds[0] <= quote.price <= bounds[1]:
                    capacity = 0
                for size in range(asset.lot_size, capacity + 1, asset.lot_size):
                    first = marginal - quote.price if side == "buy" else quote.price - marginal
                    last = first - value.slope_minor * (size - 1)
                    if last <= 0:
                        break
                    estimates.append(dict(quantity=size, estimated_gain_minor=
                        first * size - value.slope_minor * size * (size - 1) // 2))
            row[f"{side}_at_best_quote"] = estimates
        row["estimate_basis"] = (
            "Conditional on outstanding same-side commitments filling; subtracts own displayed quotes. "
            "Each size is an alternative, not an instruction. Quotes may change before execution; "
            "cash is shared across stocks. Cancel/replace may release commitments."
        )
    return rows


def stock_order(actor: str, index: int, symbol: str) -> bytes:
    return sha256(f"{actor}:{index}:{symbol}".encode()).digest()
