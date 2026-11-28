"""Market-owned labels and decoding for recorded series."""
from typing import Any

from quorum.core.presentation import EventSummary, MetricDescription, readable_time


def event_summary(kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
    """Market semantics and significant fields belong to this pack."""
    instruments = config.get("scenario_params", {}).get("instruments", [])
    def price(value: Any, symbol: str | None = None) -> str:
        currencies = {i.get("currency", "USD") for i in instruments if symbol is None or i["symbol"] == symbol}
        currency = next(iter(currencies)) if len(currencies) == 1 else None
        # Only convert currencies whose minor-unit scale is known here.
        if currency == "USD" and str(value).lstrip("-").isdigit():
            amount = int(value)
            return f"{'-' if amount < 0 else ''}${abs(amount) // 100:,}.{abs(amount) % 100:02d} USD"
        return f"{value} {currency or 'currency'} minor units"
    if kind == "core.agent_view":
        public = payload.get("public_data", {}).get("tuple", [])
        private = payload.get("private_data", {}).get("tuple", [])
        def latest(items: list[dict[str, Any]], name: str) -> dict[str, Any]:
            return next((v.get("fields", {}) for v in reversed(items)
                         if v.get("type") == "quorum.packs.market.types." + name), {})
        account = latest(private, "PrivateSnapshot").get("account", {}).get("fields", {})
        snapshot = latest(public, "PublicSnapshot")
        fields = {}
        if account:
            fields["Cash"] = price(account.get("cash", "Unavailable"))
            fields["Reserved cash"] = price(account.get("reserved_cash", "Unavailable"))
        if snapshot:
            fields["Market observation time"] = readable_time(int(snapshot.get("time_us", 0)), int(config.get("engine", {}).get("end_time_us", 0)))
        items = []
        for position in account.get("positions", {}).get("tuple", [])[:20]:
            p = position.get("fields", {})
            items.append(f"{p.get('symbol')}: {p.get('quantity')} settled shares; {p.get('reserved')} reserved")
        for asset in snapshot.get("assets", {}).get("tuple", [])[:20]:
            a = asset.get("fields", {})
            quotes = []
            for side in ("bids", "asks"):
                levels = a.get(side, {}).get("tuple", [])
                first = levels[0].get("fields", {}) if levels else {}
                quotes.append(f"best {side[:-1]} {price(first.get('price'), a.get('asset_id'))} × {first.get('quantity')} shares" if first else f"no {side}")
            items.append(f"{a.get('ticker') or a.get('asset_id')}: " + "; ".join(quotes))
        return EventSummary(title=f"What {payload.get('actor_id', 'agent')} observed", fields=fields,
                            items=tuple(items or ["No market/account snapshot was delivered yet."]))
    if kind == "core.publish" and payload.get("payload", {}).get("type") in {
        "quorum.packs.market.types.PublicSnapshot", "quorum.packs.market.types.PrivateSnapshot",
    }:
        return EventSummary(title="Market feed updated", routine=True, fields={
            "Channel": str(payload.get("channel", "")),
            "Recipients": ", ".join(payload.get("recipient_ids", {}).get("tuple", [])),
        })
    labels = {"market.trade": "Trade executed", "market.order": "Order outcome",
              "market.submit": "Submit order", "market.cancel": "Cancel order",
              "market.replace": "Replace order", "market.sampled": "Market sampled"}
    if kind not in labels:
        return None
    data = payload.get("order", {}).get("fields", {}) if kind == "market.order" else payload
    selected = {"buyer": "Buyer", "seller": "Seller", "account_id": "Account", "symbol": "Asset",
                "side": "Side", "quantity": "Shares", "price": "Price", "original_quantity": "Ordered shares",
                "filled_quantity": "Filled shares", "remaining": "Remaining shares", "status": "Status",
                "time_in_force": "Time in force", "reason": "Reason"}
    fields = {}
    for key, label in selected.items():
        value = data.get(key)
        if value is not None:
            fields[label] = price(value, data.get("symbol")) if key == "price" else str(value)
    if kind == "market.order" and payload.get("reason"):
        fields["Reason"] = str(payload["reason"])
    if kind in {"market.cancel", "market.replace"} and data.get("order_id"):
        fields["Order"] = str(data["order_id"])
    return EventSummary(title=labels[kind], fields=fields, routine=kind == "market.sampled")


def series(config: dict[str, Any]) -> list[MetricDescription]:
    instruments = config.get("scenario_params", {}).get("instruments", [])
    return [MetricDescription(key=f"market.{field}:{instrument['symbol']}",
        label=f"{instrument['symbol']} · {field}", units=units, scope="Recorded sample times",
        display_divisor=100 if field == "price" and instrument["currency"] == "USD" else 1,
        display_units="USD" if field == "price" and instrument["currency"] == "USD" else units,
        description="Recorded market samples; not an aggregate treatment effect.")
        for instrument in instruments for field, units in
        (("price", f"{instrument['currency']} minor units"), ("volume", "shares"))]


def series_points(snapshot: dict[str, Any], key: str) -> list[dict[str, Any]] | None:
    domain = snapshot.get("fields", {}).get("state", {})
    if domain.get("type") != "quorum.packs.market.types.MarketState" or domain.get("version") != 1:
        return None
    samples = domain.get("fields", {}).get("samples", {}).get("tuple", [])
    if any(p.get("type") != "quorum.packs.market.types.PriceSample" or p.get("version") != 1 for p in samples):
        raise ValueError("Malformed market sample codec")
    kind, symbol = key.split(":", 1)
    field = kind.removeprefix("market.")
    if field not in {"price", "volume"}:
        return None
    return [{"time_us": p["fields"]["time_us"], "value": p["fields"][field]}
            for p in samples if p["fields"]["symbol"] == symbol]
