"""Market-owned labels and decoding for recorded series."""
from typing import Any

from quorum.core.presentation import (
    EventSection,
    EventSummary,
    MetricDescription,
    StateFact,
    readable_time,
)


def latest_observation(items: list[dict[str, Any]], name: str) -> dict[str, Any]:
    records = [v.get("fields", {}).get("payload", {}) if v.get("type") == "quorum.core.spaces.SpaceItem" else v for v in items]
    names = {name, "DemandSnapshot", "PortfolioSnapshot", "PortfolioTradingSnapshot"} if name == "PrivateSnapshot" else {name}
    return max((v.get("fields", {}) for v in reversed(records) if v.get("type") in {"quorum.packs.market.types." + n for n in names}),
               key=lambda v: (v.get("time_us", 0), v.get("revision", 0)), default={})


def state_facts(snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
    domain = snapshot.get("fields", {}).get("state", {})
    observed_at = None
    customer_orders = []
    portfolio_values = []
    if snapshot.get("type") == "quorum.core.contracts.AgentView" and snapshot.get("version") == 1:
        observations = snapshot.get("fields", {}).get("private_data", {}).get("tuple", [])
        latest = latest_observation(observations, "PrivateSnapshot")
        observed_at = latest.get("time_us")
        accounts = [latest["account"]] if latest.get("account") else []
        customer_orders = latest.get("customer_orders", {}).get("tuple", [])
        portfolio_values = latest.get("values", {}).get("tuple", [])
    elif domain.get("type") in {"quorum.packs.market.types.MarketState", "quorum.packs.market.types.ContinuousMarketState", "quorum.packs.market.types.PortfolioState"} and domain.get("version") == 1:
        accounts = domain.get("fields", {}).get("accounts", {}).get("tuple", [])
        customer_orders = domain.get("fields", {}).get("customer_orders", {}).get("tuple", [])
        portfolio_values = domain.get("fields", {}).get("values", {}).get("tuple", [])
    else:
        return []
    result = []
    for encoded in accounts:
        account = encoded["fields"]
        actor = account["account_id"]
        if actor == "__customers":
            continue
        currency = {i.get("currency", "USD") for i in config.get("scenario_params", {}).get("instruments", [])}
        account = {**account, "available_cash": account["cash"] - account.get("reserved_cash", 0)}
        for key, label in (("cash", "Cash"), ("reserved_cash", "Reserved cash"), ("available_cash", "Available cash")):
            value = account[key]
            amount = f"{'-' if value < 0 else ''}${abs(value) // 100:,}.{abs(value) % 100:02d} USD" if currency == {"USD"} else f"{value} currency minor units"
            result.append(StateFact(key=f"{actor}:{key}", chart_key=f"market.inventory.{key}", label=label, subject=actor, value=amount,
                                    number=value, units="USD cents" if currency == {"USD"} else "currency minor units", observed_at_us=observed_at))
        for encoded_position in account.get("positions", {}).get("tuple", []):
            position = encoded_position["fields"]
            position = {**position, "available": position["quantity"] - position.get("reserved", 0)}
            for key, label in (("quantity", "Settled shares"), ("reserved", "Reserved shares"), ("available", "Available shares"), ("receivable", "Shares receivable"), ("payable", "Shares payable")):
                result.append(StateFact(key=f"{actor}:{position['symbol']}:{key}", chart_key=f"market.inventory.{position['symbol']}:{key}", label=f"{position['symbol']} · {label}", subject=actor,
                    value=str(position.get(key, 0)), number=position.get(key, 0), units="shares", observed_at_us=observed_at))
    from quorum.packs.market.demand_presentation import facts
    from quorum.packs.market.portfolio_presentation import value_facts
    return result + facts(customer_orders, observed_at) + value_facts(portfolio_values, observed_at)


def event_summary(kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
    """Market semantics and significant fields belong to this pack."""
    from quorum.packs.market.demand_presentation import event, orders_section
    from quorum.packs.market.portfolio_presentation import event as portfolio_event
    from quorum.packs.market.portfolio_presentation import value_section
    portfolio_summary = portfolio_event(kind, payload)
    if portfolio_summary is not None:
        return portfolio_summary
    demand_event = event(kind, payload, config)
    if demand_event is not None:
        return demand_event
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
        private_snapshot = latest_observation(private, "PrivateSnapshot")
        account = private_snapshot.get("account", {}).get("fields", {})
        snapshot = latest_observation(public, "PublicSnapshot")
        fields = {}
        if account:
            fields["Cash"] = price(account.get("cash", "Unavailable"))
            fields["Reserved cash"] = price(account.get("reserved_cash", "Unavailable"))
            fields["Available cash"] = price(account.get("cash", 0) - account.get("reserved_cash", 0))
            for key, label in (("cash_receivable", "Cash awaiting receipt"), ("cash_payable", "Cash awaiting payment"), ("margin_debt", "Margin debt")):
                if account.get(key):
                    fields[label] = price(account[key])
            fields["Account observation time"] = readable_time(private_snapshot.get("time_us", 0), config.get("engine", {}).get("end_time_us", 0))
        if snapshot:
            fields["Market observation time"] = readable_time(int(snapshot.get("time_us", 0)), int(config.get("engine", {}).get("end_time_us", 0)))
        items = []
        for position in account.get("positions", {}).get("tuple", [])[:20]:
            p = position.get("fields", {})
            items.append(f"{p.get('symbol')}: {p.get('quantity')} settled shares; {p.get('reserved')} reserved")
            for key, label in (("receivable", "shares awaiting receipt"), ("payable", "shares awaiting delivery"), ("borrowed", "shares borrowed"), ("lent", "shares lent")):
                if p.get(key):
                    items.append(f"{p.get('symbol')}: {p[key]} {label}")
        for asset in snapshot.get("assets", {}).get("tuple", [])[:20]:
            a = asset.get("fields", {})
            quotes = []
            for side in ("bids", "asks"):
                levels = a.get(side, {}).get("tuple", [])
                first = levels[0].get("fields", {}) if levels else {}
                quotes.append(f"best {side[:-1]} {price(first.get('price'), a.get('asset_id'))} × {first.get('quantity')} shares" if first else f"no {side}")
            items.append(f"{a.get('ticker') or a.get('asset_id')}: " + "; ".join(quotes))
        sections = []
        if "values" in private_snapshot:
            sections.append(value_section(private_snapshot["values"].get("tuple", [])))
        news = [item.get("fields", {}).get("payload", {}) for item in public + private]
        messages = [item["fields"]["text"] for item in news if item.get("type") == "quorum.packs.market.types.PortfolioNews"]
        if messages:
            sections.append(EventSection(title="News actually delivered through information spaces", items=tuple(messages[-12:])))
        if "customer_orders" in private_snapshot:
            sections.append(orders_section(private_snapshot["customer_orders"].get("tuple", []), config))
        orders = private_snapshot.get("orders", {}).get("tuple", [])
        if private_snapshot:
            sections.append(EventSection(title="Own orders in the recorded account snapshot", items=tuple(
                f"{o['fields']['side']} {o['fields']['asset_id']} at {price(o['fields']['price'], o['fields']['asset_id'])}: "
                f"{o['fields']['remaining']} remaining, {o['fields']['filled_quantity']} filled · {o['fields']['status']} · "
                f"{o['fields']['time_in_force']} · order {o['fields']['order_id']}"
                for o in orders[:20]) or ("No own orders in this snapshot.",)))
        signal = latest_observation(private, "ValueSignal")
        if signal:
            sections.append(EventSection(title="Private value estimates received", fields={
                "Signal time": readable_time(signal["time_us"], config.get("engine", {}).get("end_time_us", 0))},
                items=tuple(f"{v['fields']['symbol']}: {price(v['fields']['price'], v['fields']['symbol'])}" for v in signal.get("values", {}).get("tuple", [])[:20])))
        announcements = snapshot.get("announcements", {}).get("tuple", [])
        if announcements:
            sections.append(EventSection(title="Public announcements received", items=tuple(
                f"{a['fields']['asset_id']}: {a['fields']['text']}" for a in announcements[-20:])))
        return EventSummary(title=f"What {payload.get('actor_id', 'agent')} observed", fields=fields,
                            items=tuple(items or ["No market/account snapshot was delivered yet."]), sections=tuple(sections))
    if kind == "core.publish" and payload.get("payload", {}).get("type") in {
        "quorum.packs.market.types.PublicSnapshot", "quorum.packs.market.types.PrivateSnapshot",
    }:
        public = payload["payload"]["type"].endswith(".PublicSnapshot")
        published = event_summary("core.agent_view", {
            "public_data" if public else "private_data": {"tuple": [payload["payload"]]},
        }, config)
        return EventSummary(title="Market feed updated", routine=True, fields={
            "Channel": str(payload.get("channel", "")),
            "Recipients": ", ".join(payload.get("recipient_ids", {}).get("tuple", [])),
        }, sections=(EventSection(title="Published market snapshot" if public else "Published account snapshot",
                                  fields=published.fields, items=published.items), *published.sections) if published else ())
    labels = {"market.trade": "Trade executed", "market.order": "Order outcome",
              "market.submit": "Submit order", "market.cancel": "Cancel order",
              "market.replace": "Replace order", "market.sampled": "Market sampled",
              "market.cleared": "Trade cleared", "market.settled": "Trade settled"}
    if kind == "core.model_output":
        return EventSummary(title="Model returned " + str(payload.get("action", "an unspecified action")),
                            category="Decision", fields={k.capitalize(): price(v, payload.get("symbol")) if k == "price" else str(v)
                            for k, v in payload.items() if k in {"action", "symbol", "quantity", "price", "order_id", "time_in_force"}})
    if kind not in labels:
        return None
    data = payload.get("order", {}).get("fields", {}) if kind == "market.order" else payload
    selected = {"buyer": "Buyer", "seller": "Seller", "account_id": "Account", "symbol": "Asset",
                "side": "Side", "quantity": "Shares", "price": "Price", "original_quantity": "Ordered shares",
                "filled_quantity": "Filled shares", "remaining": "Remaining shares", "status": "Status",
                "time_in_force": "Time in force", "reason": "Reason",
                "buyer_fee": "Buyer fee", "seller_fee": "Seller fee"}
    fields = {}
    for key, label in selected.items():
        value = data.get(key)
        if value is not None:
            fields[label] = price(value, data.get("symbol")) if key in {"price", "buyer_fee", "seller_fee"} else str(value)
    if kind == "market.order" and payload.get("reason"):
        fields["Reason"] = str(payload["reason"])
    title = labels[kind]
    if kind == "market.trade":
        title = f"{data['buyer']} bought {data['quantity']} {data['symbol']} shares from {data['seller']} at {price(data['price'], data['symbol'])} each"
        fields["Total"] = price(int(data["price"]) * int(data["quantity"]), data["symbol"])
        fields["Settlement"] = "Trade execution; consult account evidence for settlement and fees."
    elif kind == "market.order":
        title = f"{data['account_id']} · {data['side']} {data['original_quantity']} {data['symbol']} · {data['status']}"
    participants = tuple(str(data[k]) for k in ("account_id", "buyer", "seller") if data.get(k))
    group = data.get("taker_order_id") if kind == "market.trade" else data.get("order_id") if kind == "market.order" else None
    return EventSummary(title=title, fields=fields, routine=kind == "market.sampled",
                        category="Trade" if kind == "market.trade" else "Order" if kind != "market.sampled" else "Sample",
                        participants=participants, group=group, priority=10 if kind == "market.trade" else 0,
                        dimension=str(data.get("symbol", "")), analysis=kind == "market.trade",
                        attention_value=data.get("price") if kind == "market.trade" else None)


def series(config: dict[str, Any]) -> list[MetricDescription]:
    from quorum.packs.market.agent_metrics import descriptions
    instruments = config.get("scenario_params", {}).get("instruments", [])
    cycle = config.get("scenario_params", {}).get("trading_cycle_us")
    extra = [MetricDescription(key="market.surplus_per_cycle_minor", label="Surplus per trading cycle",
        units="currency minor units", scope="Trading cycles anchored at simulation start",
        display_divisor=100 if instruments and instruments[0].get("currency", "USD") == "USD" else 1,
        display_units="USD" if instruments and instruments[0].get("currency", "USD") == "USD" else "currency minor units",
        parameters_json={"trading_cycle_us": cycle},
        description=f"Buyer plus seller surplus in each {cycle / 1_000_000:g}-second cycle. Half-open intervals; plotted at interval end. Includes zero-trade cycles and losses. The final point includes the observed portion of an unfinished cycle; it is not a rate.")] if cycle else []
    return descriptions(config) + extra + [MetricDescription(key=f"market.{field}:{instrument['symbol']}",
        label=f"{instrument['symbol']} · {field}", units=units,
        scope="Executed trades at each timestamp" if field == "volume" else "Recorded sample times",
        metric_version="2" if field == "volume" else "1",
        display_divisor=100 if field == "price" and instrument.get("currency", "USD") == "USD" else 1,
        display_units="USD" if field == "price" and instrument.get("currency", "USD") == "USD" else units,
        description="Executed shares summed at each trade timestamp; not cumulative or a periodically sampled rate."
                    if field == "volume" else "Recorded market samples; not an aggregate treatment effect.")
        for instrument in instruments for field, units in
        (("price", f"{instrument.get('currency', 'USD')} minor units"), ("volume", "shares"))]


def series_points(snapshot: dict[str, Any], key: str) -> list[dict[str, Any]] | None:
    if snapshot.get("codec") == "market.agent-series.v1":
        points: list[dict[str, Any]] | None = snapshot['series'].get(key)
        return points
    domain = snapshot.get("fields", {}).get("state", {})
    if domain.get("type") not in {"quorum.packs.market.types.MarketState", "quorum.packs.market.types.ContinuousMarketState", "quorum.packs.market.types.PortfolioState"} or domain.get("version") != 1:
        return None
    if key == "market.surplus_per_cycle_minor":
        from quorum.bootstrap import core_registry
        from quorum.packs.market import scenario
        from quorum.packs.market.efficiency import measure
        from quorum.packs.market.types import CyclePrivateValueSetup, MarketState

        registry = core_registry()
        scenario.register(registry)
        state = registry.codec.decode(domain)
        if not isinstance(state, MarketState) or not isinstance(state.setup, CyclePrivateValueSetup):
            return None
        start, duration = state.setup.start_time_us, state.setup.trading_cycle_us
        # Snapshots record the last processed timestamp, inclusive, not the run horizon.
        through = snapshot["fields"]["scheduler"]["fields"]["time_us"] + 1
        count = max(0, (through - start + duration - 1) // duration)
        gains = [0] * count
        measured = measure(state)
        if measured is None:
            return None
        for trade in measured["trades"]:
            index = (trade["time_us"] - start) // duration
            if not 0 <= index < count:
                raise ValueError("Trade lies outside the recorded cycle horizon")
            gains[index] += trade["realized_surplus_minor"]
        return [{"time_us": min(start + (i + 1) * duration, through), "value": gain}
                for i, gain in enumerate(gains)]
    kind, symbol = key.split(":", 1)
    field = kind.removeprefix("market.")
    if field == "volume":
        trades = domain.get("fields", {}).get("trades", {}).get("tuple")
        if trades is None:
            return None
        volumes: dict[int, int] = {}
        for trade in trades:
            if trade.get("type") != "quorum.packs.market.types.Trade" or trade.get("version") != 1:
                raise ValueError("Malformed market trade codec")
            values = trade["fields"]
            time, quantity = values["time_us"], values["quantity"]
            if type(time) is not int or time < 0 or type(quantity) is not int or quantity <= 0:
                raise ValueError("Invalid recorded trade time or quantity")
            if values["symbol"] == symbol:
                volumes[time] = volumes.get(time, 0) + quantity
        return [{"time_us": time, "value": value} for time, value in sorted(volumes.items())]
    samples = domain.get("fields", {}).get("samples", {}).get("tuple", [])
    if any(p.get("type") != "quorum.packs.market.types.PriceSample" or p.get("version") != 1 for p in samples):
        raise ValueError("Malformed market sample codec")
    if field != "price":
        return None
    return [{"time_us": p["fields"]["time_us"], "value": p["fields"][field]}
            for p in samples if p["fields"]["symbol"] == symbol]
