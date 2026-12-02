from dataclasses import replace
from itertools import product

from quorum.packs.market.portfolio import baseline, current_period, measures, optimum, utility
from quorum.packs.market.types import (
    Account,
    Instrument,
    PortfolioSetup,
    PortfolioState,
    PortfolioValue,
    Position,
)


def state(lot=1):
    values = tuple(PortfolioValue(account_id=a, symbol="X", intercept_minor=v, slope_minor=s, max_shares=4)
                   for a, v, s in [("A", 110, 10), ("B", 100, 5), ("C", 80, 0)])
    instruments = (Instrument(symbol="X", currency="USD", tick_size=1, lot_size=lot, reference_price=100, issued_shares=4),)
    accounts = tuple(Account(account_id=v.account_id, cash=10000, positions=(Position(symbol="X", quantity=4 if v.account_id == "C" else 0),)) for v in values)
    setup = PortfolioSetup(instruments=instruments, accounts=accounts, sample_interval_us=1,
        public_source="world", private_sources=(), values=values, events_json="[]")
    return baseline(PortfolioState(setup=setup, instruments=instruments, accounts=accounts, values=values), 0)


def test_optimizer_matches_exhaustive_allocations_including_lots():
    for lot in (1, 2):
        s = state(lot)
        brute = max(sum(utility(v, q) for v, q in zip(s.values, quantities))
                    for quantities in product(range(0, 5, lot), repeat=3) if sum(quantities) == 4)
        best, allocation = optimum(s)
        assert best == brute and sum(allocation.values()) == 4


def test_resale_uses_current_inventory_not_cumulative_trade_volume():
    s = state()
    allocated = replace(s, accounts=tuple(replace(a, positions=(Position(symbol="X", quantity=q),))
                                          for a, q in zip(s.accounts, (2, 2, 0))))
    assert measures(allocated)["allocative_efficiency_percent"] == 100
    assert measures(replace(allocated, accounts=s.accounts))["allocative_efficiency_percent"] == 0


def test_news_revaluation_does_not_create_trading_gains():
    s = state()
    changed = baseline(replace(s, values=tuple(replace(v, intercept_minor=v.intercept_minor + 1000) for v in s.values)), 10)
    assert measures(changed)["realized_surplus_minor"] == 0
    assert measures(changed)["maximum_surplus_minor"] == measures(s)["maximum_surplus_minor"]


def test_negative_efficiency_and_zero_opportunity_remain_explicit():
    s = state()
    s = baseline(replace(s, accounts=tuple(replace(a, positions=(Position(symbol="X", quantity=q),))
                                          for a, q in zip(s.accounts, (4, 0, 0)))), 0)
    bad = replace(s, accounts=state().accounts)
    assert measures(bad)["allocative_efficiency_percent"] < 0
    flat = baseline(replace(s, values=tuple(replace(v, intercept_minor=100, slope_minor=0) for v in s.values)), 0)
    assert measures(flat)["allocative_efficiency_percent"] is None


def test_period_summary_weights_opportunities_not_percentages():
    s = state()
    p = replace(current_period(s, 10), actual_welfare_minor=s.starting_welfare_minor + 20)
    later = replace(baseline(s, 10), periods=(p,), period_index=1)
    assert measures(later)["allocative_efficiency_percent"] == 100 * 20 / (2 * (s.optimal_welfare_minor-s.starting_welfare_minor))
