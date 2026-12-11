"""Market economics and readable result definitions, independent of storage and UI."""
from typing import Any

from quorum.core.presentation import EventSection, EventSummary, OutcomeReport, OutcomeTable

ARTIFACTS = ("portfolio_allocation.json", "allocative_efficiency.json", "negotiation_behavior.json", "diagnostics.json")


def communication(content: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
    kind, data = content.get("type", "").rsplit(".", 1)[-1], content.get("fields", {})
    if kind in {"TraderMessage", "PortfolioNews"}:
        return EventSummary(title="Agent message" if kind == "TraderMessage" else "Market news",
            fields={k.replace("_", " ").capitalize(): str(data[k]) for k in ("sender_id", "symbol", "text") if k in data})
    if kind in {"PublicSnapshot", "PrivateSnapshot", "PortfolioSnapshot", "PortfolioTradingSnapshot", "DemandSnapshot"}:
        from quorum.packs.market.presentation import event_summary
        public = kind == "PublicSnapshot"
        summary = event_summary("core.agent_view", {"public_data" if public else "private_data": {"tuple": [content]}}, config)
        if summary:
            sections = tuple(s.model_copy(update={"title": s.title.replace("received", "included")}) for s in summary.sections)
            account_id = data.get("account", {}).get("fields", {}).get("account_id")
            fields = {**({"Account": str(account_id)} if account_id else {}), **summary.fields}
            return summary.model_copy(update={"title": "Public market update" if public else "Private account update", "fields": fields, "sections": sections})
    return None


def report(config: dict[str, Any], artifacts: dict[str, Any]) -> OutcomeReport:
    portfolio = artifacts.get("portfolio_allocation.json", {})
    summary = portfolio.get("summary", artifacts.get("allocative_efficiency.json", {}))
    behavior = artifacts.get("negotiation_behavior.json", {}).get("agents", {})
    diagnostics = artifacts.get("diagnostics.json", {})
    currencies = {i.get("currency", "USD") for i in config.get("scenario_params", {}).get("instruments", [])}

    def number(value: int | float | None) -> str:
        return "Unavailable" if value is None else f"{value:,.2f}" if isinstance(value, float) else str(value)

    def money(value: int | float | None) -> str:
        if value is None:
            return "Unavailable"
        return f"{value / 100:,.2f} USD" if currencies == {"USD"} else f"{value:,} currency minor units"

    efficiency = summary.get("allocative_efficiency_percent")
    sections = [EventSection(title="Market results", fields={
        "Allocative efficiency": "Unavailable" if efficiency is None else f"{efficiency:,.2f}%",
        "Gains realized": money(summary.get("realized_surplus_minor")),
        "Available gains": money(summary.get("maximum_surplus_minor")),
    }, items=("Efficiency measures gains realized relative to the scenario's allocation benchmark; it is not an agent's profit.",
        "For changing valuations, portfolio gains and opportunities are summed across valuation periods, excluding revaluation itself."))]
    tables = []
    assets = diagnostics.get("assets", {})
    if assets:
        tables.append(OutcomeTable(title="Trading activity", description="Executed trades and split-adjusted volume per asset.",
            columns=("Asset", "Trades", "Volume (shares)"), rows=tuple(
                (symbol, number(v.get("trade_count")), number(v.get("volume_final_units"))) for symbol, v in assets.items())))
    accounts = {a["account_id"]: a for a in portfolio.get("accounts", [])}
    rows = []
    for actor in config.get("actors", []):
        name = actor["actor_id"]
        account, activity = accounts.get(name, {}), behavior.get(name, {})
        cash, initial = account.get("cash_minor"), account.get("initial_cash_minor")
        rows.append((name, money(initial), money(cash), money(cash - initial if cash is not None and initial is not None else None),
            number(activity.get("executed_quantity")), number(activity.get("messages_sent")), number(activity.get("runtime_failures"))))
    tables.append(OutcomeTable(title="Agent results", description="Cash change includes payments for holdings and is not profit. Executed shares count each agent's side of a trade. Unavailable means the required report or value was not recorded.",
        columns=("Agent", "Starting cash", "Final cash", "Cash change", "Executed shares", "Messages sent", "Runtime failures"), rows=tuple(rows)))
    holdings = tuple((name, p["symbol"], number(p.get("initial_quantity")), number(p.get("quantity")))
        for name, a in accounts.items() for p in a.get("positions", []))
    if holdings:
        tables.append(OutcomeTable(title="Allocation results", description="Starting settled shares versus final economic holdings (settled plus receivable minus payable). These quantities do not measure profit.",
            columns=("Agent", "Asset", "Starting shares", "Final shares"), rows=holdings))
    return OutcomeReport(title="Market outcomes", description="Whole-run results from recorded accounting and behavior reports. Shared timeline filters do not recompute these results.", sections=tuple(sections), tables=tuple(tables))
