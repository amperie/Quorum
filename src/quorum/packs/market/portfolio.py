"""Inventory welfare, with no gain credited for price changes or repeated turnover."""
import heapq
from dataclasses import replace
from typing import Any

from quorum.packs.market.types import AllocationPeriod, PortfolioState, PortfolioValue


def utility(value: PortfolioValue, quantity: int) -> int:
    return quantity * value.intercept_minor - value.slope_minor * quantity * (quantity - 1) // 2


def welfare(state: PortfolioState) -> int:
    quantities = {(a.account_id, p.symbol): p.quantity for a in state.accounts for p in a.positions}
    return sum(utility(v, quantities[v.account_id, v.symbol]) for v in state.values)


def optimum(state: PortfolioState) -> tuple[int, dict[tuple[str, str], int]]:
    """Exact separable concave allocation on each stock's lot grid; cash is excluded."""
    allocation = {(v.account_id, v.symbol): 0 for v in state.values}
    total = 0
    for instrument in state.instruments:
        lot = instrument.lot_size
        values = {v.account_id: v for v in state.values if v.symbol == instrument.symbol}
        heap = [(-(utility(v, lot) - utility(v, 0)), actor) for actor, v in values.items() if v.max_shares >= lot]
        heapq.heapify(heap)
        for _ in range(instrument.issued_shares // lot):
            if not heap:
                raise ValueError("portfolio capacities cannot hold issued supply")
            negative, actor = heapq.heappop(heap)
            total -= negative
            key = actor, instrument.symbol
            allocation[key] += lot
            q, value = allocation[key], values[actor]
            if q + lot <= value.max_shares:
                heapq.heappush(heap, (-(utility(value, q + lot) - utility(value, q)), actor))
    return total, allocation


def baseline(state: PortfolioState, time_us: int) -> PortfolioState:
    return replace(state, period_start_us=time_us, starting_welfare_minor=welfare(state),
                   optimal_welfare_minor=optimum(state)[0])


def current_period(state: PortfolioState, time_us: int) -> AllocationPeriod:
    return AllocationPeriod(index=state.period_index, start_time_us=state.period_start_us,
        end_time_us=time_us, starting_welfare_minor=state.starting_welfare_minor,
        actual_welfare_minor=welfare(state), optimal_welfare_minor=state.optimal_welfare_minor)


def measures(state: PortfolioState) -> dict[str, Any]:
    gain = welfare(state) - state.starting_welfare_minor
    opportunity = state.optimal_welfare_minor - state.starting_welfare_minor
    total_gain = gain + sum(p.actual_welfare_minor - p.starting_welfare_minor for p in state.periods)
    total_opportunity = opportunity + sum(p.optimal_welfare_minor - p.starting_welfare_minor for p in state.periods)
    return dict(allocative_efficiency_percent=100 * total_gain / total_opportunity if total_opportunity else None,
        period_allocative_efficiency_percent=100 * gain / opportunity if opportunity else None,
        realized_surplus_minor=total_gain, maximum_surplus_minor=total_opportunity,
        remaining_gains_minor=opportunity - gain, period_realized_surplus_minor=gain,
        period_maximum_surplus_minor=opportunity, valuation_period=state.period_index)
