"""Researcher-facing demand views; never used to construct agent observations."""
from typing import Any

from quorum.core.presentation import EventSection, EventSummary, StateFact, readable_time

MEASUREMENTS = {
    "customer_orders": ("Customer orders received", "orders"),
    "fulfilled_orders": ("Customer orders fulfilled", "orders"),
    "expired_orders": ("Customer orders expired", "orders"),
    "outstanding_demand": ("Outstanding customer demand", "shares"),
    "fulfillment_rate_percent": ("Fulfillment rate of resolved orders", "%"),
    "mean_fulfillment_seconds": ("Mean time to fulfillment", "seconds"),
    "rewards_minor": ("Customer rewards received", "currency minor units"),
    "endowed_quantity": ("External asset endowments", "shares"),
    "consumed_quantity": ("Assets consumed for customers", "shares"),
    "trading_cash_flow_minor": ("Net trading cash flow (not profit)", "currency minor units"),
}


def orders_section(encoded: list[dict[str, Any]], config: dict[str, Any]) -> EventSection:
    horizon = config.get("engine", {}).get("end_time_us", 0)
    return EventSection(title="Private customer orders received", items=tuple(
        f"{o['fields']['order_id']}: {o['fields']['quantity']} {o['fields']['symbol']}, "
        f"reward {o['fields']['reward_minor']} minor units, "
        f"deadline {readable_time(o['fields']['deadline_us'], horizon)} (exclusive), {o['fields']['status']}"
        for o in encoded) or ("No customer orders in this observation.",))


def event(kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
    labels = {"market.customer_arrived": "Customer order arrived", "market.customer_fulfilled": "Customer order fulfilled",
        "market.customer_expired": "Customer order expired", "market.endowment": "Asset endowment received",
        "market.consumption_reward": "Inventory consumed and reward paid"}
    if kind not in labels:
        return None
    fields = {k.replace("_", " ").capitalize(): str(v) for k, v in payload.items() if v is not None}
    for key in ("deadline_us", "arrived_at_us", "resolved_at_us", "time_us"):
        if payload.get(key) is not None:
            fields[key.replace("_", " ").capitalize()] = readable_time(payload[key], config.get("engine", {}).get("end_time_us", 0))
    return EventSummary(title=labels[kind], category="Customer demand", fields=fields,
        participants=(payload["account_id"],), dimension=payload["symbol"],
        scope="Researcher evidence; private customer information", priority=5)


def facts(encoded: list[dict[str, Any]], observed_at: int | None = None) -> list[StateFact]:
    orders = [o["fields"] for o in encoded]
    facts = []
    for actor in sorted({o["account_id"] for o in orders}):
        own = [o for o in orders if o["account_id"] == actor]
        for symbol in sorted({o["symbol"] for o in own}):
            quantity = sum(o["quantity"] for o in own if o["symbol"] == symbol and o["status"] == "active")
            facts.append(StateFact(key=f"{actor}:demand:{symbol}", chart_key=f"market.demand.{symbol}",
                label=f"{symbol} · Outstanding customer demand", subject=actor, number=quantity,
                value=str(quantity), units="shares", observed_at_us=observed_at))
        for status in ("fulfilled", "expired"):
            count = sum(o["status"] == status for o in own)
            facts.append(StateFact(key=f"{actor}:customer:{status}", chart_key=f"market.customer.{status}",
                label=f"Customer orders {status} in this snapshot", subject=actor, number=count,
                value=str(count), units="orders", observed_at_us=observed_at))
    return facts
