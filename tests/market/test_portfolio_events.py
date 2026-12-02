from dataclasses import replace

from quorum.packs.market.portfolio import measures
from quorum.packs.market.portfolio_config import PortfolioEventConfig
from quorum.packs.market.portfolio_events import apply, schedule
from quorum.packs.market.types import PortfolioChange, PortfolioEvent
from tests.market.test_portfolio_welfare import state


def test_reproducible_events_and_delayed_publication():
    events = [PortfolioEventConfig(event_id="earnings", at_round=2,
        effects=[dict(kind="fundamental_shift", symbol="X", delta=20, jitter=5)],
        publications=[dict(text="Earnings at round {round}", delay_rounds=2)])]
    kwargs = dict(seed=7, episode="test", start=100, end=200, interval=10, public_source="public", private_sources={})
    result = schedule(events, **kwargs)
    assert result == schedule(events, **kwargs)
    assert [r.due_time_us for r in result] == [120, 140]
    assert result[1].payload.news.text == "Earnings at round 2"
    assert result[1].payload.news.occurred_at_us == 120


def test_simultaneous_changes_close_one_period_and_exclude_revaluation():
    s = state()
    effects = tuple(PortfolioEvent(event_id=str(i), kind="preference_shift", symbol="X", agents=(actor,), delta=delta)
                    for i, actor, delta in [(0, "A", -40), (1, "C", 60)])
    changed, events = apply(s, PortfolioChange(effects=effects), 10)
    assert changed.period_index == 1 and len(changed.periods) == 1
    assert measures(changed)["period_realized_surplus_minor"] == 0
    assert len([e for e in events if e.kind == "market.allocation_period"]) == 1
    unchanged, _ = apply(changed, PortfolioChange(effects=(replace(effects[0], delta=0),)), 20)
    assert unchanged == changed


def test_information_only_events_do_not_change_baselines():
    e = PortfolioEventConfig(event_id="rumor", every_rounds=3, starting_round=1,
        publications=[dict(audience="private", agents=["A"], text="Unverified rumor")])
    requests = schedule([e], seed=0, episode="e", start=0, end=8, interval=1,
                        public_source="world", private_sources={"A": "A_source"})
    assert [r.due_time_us for r in requests] == [1, 4, 7]
    assert all(r.kind == "market.portfolio_news" and r.payload.space_id == "A_source" for r in requests)


def test_probability_zero_disables_effect_and_disclosure():
    e = PortfolioEventConfig(event_id="off", every_rounds=1, probability_bps=0,
                             publications=[dict(text="Never sent")])
    assert schedule([e], seed=0, episode="e", start=0, end=10, interval=1, public_source="world", private_sources={}) == ()
