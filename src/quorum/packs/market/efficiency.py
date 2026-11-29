"""Static induced-value double-auction welfare, in integer currency minor units.

Efficiency = 100 * realized gains / maximum gains. Transaction prices split
surplus between buyers and sellers; they cancel in aggregate. Values are per
share, with one marginal schedule entry per instrument lot. No resale/reset.
"""
from typing import Any

from quorum.packs.market.types import MarketState, PrivateValueSetup


def interval_measure(state: MarketState, start_us: int, end_us: int,
                     welfare: dict[str, Any]) -> tuple[float | None, str]:
    """Completed half-open time slice; benchmark the remaining marginal schedules."""
    if end_us <= start_us:
        return None, "No completed time slice yet."
    assert isinstance(state.setup, PrivateValueSetup)
    consumed: dict[tuple[str, str], int] = {}
    lots = {i.symbol: i.lot_size for i in state.setup.instruments}
    for trade in state.trades:
        if trade.time_us < start_us:
            for actor in (trade.buyer, trade.seller):
                key = (actor, trade.symbol)
                consumed[key] = consumed.get(key, 0) + trade.quantity // lots[trade.symbol]
    maximum = 0
    for symbol, lot in lots.items():
        remaining = {side: sorted((value for schedule in state.setup.private_values
                     if schedule.symbol == symbol and schedule.side == side
                     for value in schedule.values_minor[consumed.get((schedule.account_id, symbol), 0):]),
                     reverse=side == "buy") for side in ("buy", "sell")}
        maximum += lot * sum(max(0, v - c) for v, c in zip(remaining["buy"], remaining["sell"]))
    realized = sum(t["realized_surplus_minor"] for t in welfare["trades"] if start_us <= t["time_us"] < end_us)
    explanation = (f"Slice [{start_us}, {end_us}) microseconds: realized gains {realized}; "
                   f"maximum remaining gains at slice start {maximum}, in currency minor units. "
                   "Trades at the end timestamp belong to the next slice. Researcher-only measurement.")
    if not maximum:
        return None, explanation + " No positive gains remained at slice start; efficiency is undefined."
    return 100 * realized / maximum, explanation


def measure(state: MarketState) -> dict[str, Any] | None:
    if not isinstance(state.setup, PrivateValueSetup):
        return None
    schedules = {(v.account_id, v.symbol): v for v in state.setup.private_values}
    lots = {i.symbol: i.lot_size for i in state.setup.instruments}
    maxima = {}
    marginal_gains = {}
    for symbol, lot in lots.items():
        buyers = sorted((x for v in schedules.values() if v.symbol == symbol and v.side == "buy"
                         for x in v.values_minor), reverse=True)
        sellers = sorted(x for v in schedules.values() if v.symbol == symbol and v.side == "sell" for x in v.values_minor)
        marginal_gains[symbol] = [lot * (v - c) for v, c in zip(buyers, sellers)]
        maxima[symbol] = sum(max(0, gain) for gain in marginal_gains[symbol])
    maximum = sum(maxima.values())
    reason = None if maximum else "No positive gains from trade are feasible under the configured private-value schedules."
    consumed = dict.fromkeys(schedules, 0)
    agents = dict.fromkeys((v.account_id for v in schedules.values()), 0)
    buyer_total = seller_total = 0
    volume = dict.fromkeys(lots, 0)
    volume_maximum = 0
    volume_efficiency = None
    trades = []
    series: list[dict[str, Any]] = [{"time_us": state.setup.start_time_us, "realized_surplus_minor": 0,
               "buyer_surplus_minor": 0, "seller_surplus_minor": 0,
               "allocative_efficiency_percent": 0.0 if maximum else None,
               "executed_volume_efficiency_percent": None}]
    for trade in state.trades:
        lot = lots[trade.symbol]
        if trade.quantity <= 0 or trade.quantity % lot or trade.unit_factor != 1 or trade.buyer_fee or trade.seller_fee:
            raise ValueError("trade is outside the static private-value benchmark")
        totals = []
        for actor, side in ((trade.buyer, "buy"), (trade.seller, "sell")):
            key = (actor, trade.symbol)
            schedule = schedules.get(key)
            if schedule is None or schedule.side != side:
                raise ValueError("trade has no matching private-value schedule")
            start, end = consumed[key], consumed[key] + trade.quantity // lot
            if end > len(schedule.values_minor):
                raise ValueError("trade exceeds private-value capacity")
            totals.append(lot * sum(schedule.values_minor[start:end]))
            consumed[key] = end
        buyer = totals[0] - trade.price * trade.quantity
        seller = trade.price * trade.quantity - totals[1]
        buyer_total += buyer
        seller_total += seller
        agents[trade.buyer] += buyer
        agents[trade.seller] += seller
        realized = buyer_total + seller_total
        volume[trade.symbol] += trade.quantity // lot
        volume_maximum = sum(sum(marginal_gains[symbol][:count]) for symbol, count in volume.items())
        volume_efficiency = 100 * realized / volume_maximum if volume_maximum > 0 else None
        if realized > maximum:
            raise ValueError("realized surplus exceeds the feasible benchmark")
        trades.append({"trade_id": trade.trade_id, "time_us": trade.time_us, "symbol": trade.symbol,
                       "buyer": trade.buyer, "seller": trade.seller, "quantity": trade.quantity,
                       "price_minor": trade.price, "buyer_value_minor": totals[0], "seller_cost_minor": totals[1],
                       "buyer_surplus_minor": buyer, "seller_surplus_minor": seller,
                       "realized_surplus_minor": buyer + seller})
        series.append({"time_us": trade.time_us, "trade_id": trade.trade_id,
                       "buyer_surplus_minor": buyer_total, "seller_surplus_minor": seller_total,
                       "realized_surplus_minor": realized,
                       "allocative_efficiency_percent": 100 * realized / maximum if maximum else None,
                       "executed_volume_efficiency_percent": volume_efficiency})
    return {"benchmark": "static-private-values-v1", "maximum_surplus_minor": maximum,
            "maximum_surplus_by_asset": maxima, "buyer_surplus_minor": buyer_total,
            "seller_surplus_minor": seller_total, "realized_surplus_minor": buyer_total + seller_total,
            "allocative_efficiency_percent": series[-1]["allocative_efficiency_percent"],
            "executed_volume_efficiency_percent": volume_efficiency,
            "maximum_surplus_at_executed_volume_minor": volume_maximum,
            "executed_volume_missing_reason": None if volume_efficiency is not None else
                "No trades executed." if not trades else "No positive benchmark surplus at the executed volume.",
            "efficiency_missing_reason": reason, "agent_surplus_minor": agents,
            "trades": trades, "series": series}
