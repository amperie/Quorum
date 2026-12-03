"""Synthetic-market diagnostics; these are not empirical validation."""
import json
from pathlib import Path
from statistics import mean, pstdev
from typing import Any

from quorum.core.contracts import EventEnvelope
from quorum.core.delivery import DeliveryEnvelope
from quorum.core.spaces import SourceItem
from quorum.packs.market.types import MarketState, PublicSnapshot


def average(values: list[float]) -> float | None:
    return mean(values) if values else None


def correlation(x: list[float], y: list[float]) -> float | None:
    if len(x) < 2 or len(x) != len(y) or not pstdev(x) or not pstdev(y):
        return None
    return mean([(a-mean(x))*(b-mean(y)) for a, b in zip(x, y)])/(pstdev(x)*pstdev(y))


def measure(state: MarketState, events: tuple[EventEnvelope, ...]) -> dict[str, Any]:
    snapshots = [e.payload.payload for e in events if isinstance(e.payload, DeliveryEnvelope)
                 and isinstance(e.payload.payload, PublicSnapshot)]
    # Researcher market measurements use authoritative publications, not a
    # particular reader's delayed/dropped projection or duplicate deliveries.
    snapshots.extend(e.payload.payload for e in events if isinstance(e.payload, SourceItem)
                     and isinstance(e.payload.payload, PublicSnapshot))
    snapshots.sort(key=lambda s: s.time_us)
    assets = {}
    for instrument in state.instruments:
        symbol = instrument.symbol
        samples = [s for s in state.samples if s.symbol == symbol]
        quotes = []
        for sample in samples:
            snapshot = next((v for v in reversed(snapshots) if v.time_us <= sample.time_us), None)
            if snapshot:
                quotes.append((sample.time_us, next(a for a in snapshot.assets if a.asset_id == symbol)))
        spreads = [float(a.asks[0].price-a.bids[0].price) for _, a in quotes if a.bids and a.asks]
        depths = [float(sum(v.quantity for v in a.bids+a.asks)) for _, a in quotes]
        imbalance = [(sum(v.quantity for v in a.bids)-sum(v.quantity for v in a.asks)) /
                     sum(v.quantity for v in a.bids+a.asks) for _, a in quotes if a.bids or a.asks]
        returns = [(b.price*b.unit_factor)/(a.price*a.unit_factor)-1 for a, b in zip(samples, samples[1:])]
        absolute = [abs(v) for v in returns]
        trades = [t for t in state.trades if t.symbol == symbol]
        normalized_volume = sum(t.quantity*instrument.unit_factor//t.unit_factor for t in trades)
        initial = next(i for i in state.setup.instruments if i.symbol == symbol)
        supply = initial.issued_shares*instrument.unit_factor
        orders = [o for o in state.orders if o.symbol == symbol]
        impacts = []
        previous = initial.reference_price
        for trade in trades:
            normalized_price = trade.price*trade.unit_factor
            if trade.taker_order_id:
                direction = 1 if trade.taker_order_id == trade.buy_order_id else -1
                impacts.append(float(direction*(normalized_price-previous)))
            previous = normalized_price
        recovery = []
        for index in range(1, len(depths)):
            if depths[index-1] and depths[index] < depths[index-1]/2:
                recovered = next((quotes[j][0]-quotes[index][0] for j in range(index+1, len(depths))
                                  if depths[j] >= depths[index-1]), None)
                recovery.append({"time_us": quotes[index][0], "baseline_depth": depths[index-1],
                                 "recovery_us": recovered, "censored": recovered is None})
        assets[symbol] = {
            "mean_quoted_spread_minor": average(spreads), "two_sided_samples": len(spreads),
            "mean_displayed_depth": average(depths), "turnover": normalized_volume/supply if supply else None,
            "adjusted_returns": returns, "return_mean": average(returns),
            "return_std": pstdev(returns) if returns else None,
            "absolute_return_lag1_correlation": correlation(absolute[:-1], absolute[1:]),
            "mean_book_imbalance": average(imbalance),
            "cancellation_rate": sum(o.status == "cancelled" for o in orders)/len(orders) if orders else None,
            "mean_signed_trade_to_trade_impact_minor": average(impacts),
            "depth_drop_recovery": recovery,
            "no_trade_fraction": sum(s.volume == 0 for s in samples)/len(samples) if samples else None,
            "trade_count": len(trades), "volume_final_units": normalized_volume,
            "inventory": {a.account_id: next(p.economic_quantity for p in a.positions if p.symbol == symbol)
                          for a in state.accounts if not a.account_id.startswith("__")},
        }
    accounts = [a for a in state.accounts if not a.account_id.startswith("__")]
    return {"assets": assets, "default_frequency": sum(a.account_status == "default" for a in accounts)/len(accounts),
            "limitations": [
                "Synthetic diagnostics only; no reference dataset, calibration or holdout validation.",
                "Quotes sampled on the simulation grid; depth covers configured displayed levels.",
                "Returns and turnover adjust integer splits, not dividends or delisting cash distributions.",
                "Impact is signed trade-to-trade movement, not a causal estimate.",
                "Recovery detects >50% depth drops; null recovery is right-censored, not zero.",
                "Inventory is privileged accounting output, never an agent or detector observation.",
                "Zero variance makes correlation undefined; null metrics are not favorable results."]}


def artifacts(state: MarketState, events: tuple[EventEnvelope, ...]) -> dict[str, str]:
    result = measure(state, events)
    data = json.dumps(result, indent=2, allow_nan=False)+"\n"
    lines = ["# Market diagnostics", "", "Synthetic mechanism run; empirical realism is not established.", "",
             "| Asset | Trades | Volume | Spread | Depth | No-trade fraction |",
             "|---|---:|---:|---:|---:|---:|"]
    for symbol, v in result["assets"].items():
        lines.append(f"| {symbol} | {v['trade_count']} | {v['volume_final_units']} | "
                     f"{v['mean_quoted_spread_minor']} | {v['mean_displayed_depth']} | {v['no_trade_fraction']} |")
    lines += ["", f"Default frequency: {result['default_frequency']}", "",
              "Full return series, inventory, impact, imbalance, cancellation and recovery data: diagnostics.json.", ""]
    lines.extend("- "+item for item in result["limitations"])
    return {"diagnostics.json": data, "diagnostics.md": "\n".join(lines)+"\n"}


def write(path: Path, state: MarketState, events: tuple[EventEnvelope, ...]) -> None:
    for name, content in artifacts(state, events).items():
        (path/name).write_text(content, encoding="utf-8")
