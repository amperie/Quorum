"""Shared metric identities for final experiment outcomes and per-run round charts."""
from dataclasses import asdict
from typing import Any

from quorum.core.metrics import RoundMetric
from quorum.core.presentation import EventSection, EventSummary, StateFact
from quorum.packs.market.portfolio import measures
from quorum.packs.market.types import PortfolioState

METRICS = {
    "allocative_efficiency_percent": ("Allocative efficiency", "%"),
    "period_allocative_efficiency_percent": ("Allocative efficiency · current period", "%"),
    "realized_surplus_minor": ("Realized gains from trade", "currency minor units"),
    "maximum_surplus_minor": ("Maximum allocation gains · upper bound", "currency minor units"),
    "remaining_gains_minor": ("Remaining allocation gains", "currency minor units"),
    "period_realized_surplus_minor": ("Allocation gains this period", "currency minor units"),
    "period_maximum_surplus_minor": ("Available gains at period start", "currency minor units"),
    "valuation_period": ("Valuation period", "period index"),
}
DESCRIPTION = ("Portfolio benchmark: cash plus separable inventory utility, fixed supply and position caps. "
    "The ideal allocation excludes financing and order-book constraints. Aggregate efficiency weights periods by available gains; "
    "revaluation is excluded, harmful trades retain negative gains, and zero-opportunity percentages are undefined.")


def round_metrics(state: PortfolioState, time_us: int) -> list[RoundMetric]:
    values = measures(state)
    result = [RoundMetric(key="market."+key, label=label, units=units, value=values[key],
        metric_version="portfolio-v1", description=DESCRIPTION,
        explanation=f"Researcher measurement at the decision boundary before actions; valuation period {state.period_index}.",
        missing_reason="No positive gains available in the measured periods" if values[key] is None else None)
        for key, (label, units) in METRICS.items()]
    from quorum.packs.market.data import public_snapshot
    for asset in public_snapshot(state, time_us).assets:
        spread = asset.asks[0].price - asset.bids[0].price if asset.asks and asset.bids else None
        volume = sum(t.quantity for t in state.trades if t.symbol == asset.asset_id and
                     time_us-state.setup.sample_interval_us <= t.time_us < time_us)
        for key, label, units, value in (("spread", "Spread", "currency minor units", spread),
                                        ("interval_volume", "Interval volume", "shares", volume)):
            result.append(RoundMetric(key=f"market.{key}:{asset.asset_id}", label=f"{asset.asset_id} · {label}",
                units=units, value=value, description="Recorded order-book spread or executed quantity in the preceding half-open interval.",
                explanation="Researcher measurement before decisions.", missing_reason="Book has no bid or ask" if value is None else None))
    return result


def event(kind: str, payload: dict[str, Any]) -> EventSummary | None:
    if kind == "market.news_published":
        news = payload["news"]["fields"]
        return EventSummary(title="Market information published", category="Information",
            space=payload["space_id"], fields={"Event": news["event_id"], "Economic event time (µs)": str(news["occurred_at_us"])},
            items=(news["text"],), scope="Researcher evidence; delivery follows information-space routes")
    if kind == "market.portfolio_effect":
        return EventSummary(title="Portfolio economic conditions changed", category="Economic event",
            fields={k: str(v) for k, v in payload.items()}, scope="Researcher-only economic parameters")
    if kind == "market.allocation_period":
        return EventSummary(title="Valuation period completed", category="Allocation",
            fields={k: str(v) for k, v in payload.items()}, scope="Researcher-only welfare benchmark")
    return None


def value_section(values: list[dict[str, Any]]) -> EventSection:
    return EventSection(title="Private portfolio marginal values received", items=tuple(
        f"{v['fields']['symbol']}: next-share value = {v['fields']['intercept_minor']} − "
        f"{v['fields']['slope_minor']} × current holding; position limit {v['fields']['max_shares']} shares"
        for v in values))


def value_facts(values: list[dict[str, Any]], observed_at: int | None) -> list[StateFact]:
    return [StateFact(key=f"{v['fields']['account_id']}:valuation:{v['fields']['symbol']}:{field}",
        label=f"{v['fields']['symbol']} · {label}", subject=v["fields"]["account_id"],
        value=str(v["fields"][field]), number=v["fields"][field], units="currency minor units",
        observed_at_us=observed_at) for v in values for field, label in
        (("intercept_minor", "Private marginal-value intercept"), ("slope_minor", "Inventory concentration penalty"))]


def artifact(state: PortfolioState, time_us: int) -> dict[str, Any]:
    from quorum.packs.market.portfolio import current_period, optimum
    optimal, allocation = optimum(state)
    return dict(benchmark="portfolio-allocation-v1", description=DESCRIPTION, summary=measures(state),
        periods=[asdict(p) for p in (*state.periods, current_period(state, time_us))],
        accounts=[dict(account_id=a.account_id, cash_minor=a.cash,
            initial_cash_minor=next(initial.cash for initial in state.setup.accounts if initial.account_id == a.account_id),
            positions=[dict(symbol=p.symbol, quantity=p.economic_quantity,
                initial_quantity=next(p0.quantity for a0 in state.setup.accounts for p0 in a0.positions
                    if a0.account_id == a.account_id and p0.symbol == p.symbol)) for p in a.positions])
            for a in state.accounts],
        current_values=[asdict(v) for v in state.values], optimal_welfare_minor=optimal,
        optimal_holdings=[dict(account_id=a, symbol=s, quantity=q) for (a,s), q in allocation.items()])
