import pytest

from quorum.packs.market.portfolio_config import PortfolioConfig, PortfolioEventConfig


def test_information_only_and_seeded_recurring_events_are_configurable():
    event = PortfolioEventConfig(event_id="rumor", every_rounds=5, starting_round=2,
        ending_round=90, probability_bps=5000, publications=[dict(audience="private",
            agents=["A"], text="Message {event_id} at {round}", delay_rounds=2)])
    assert not event.effects and event.publications[0].delay_rounds == 2


@pytest.mark.parametrize("data", [
    dict(at_round=1, every_rounds=2), dict(),
    dict(at_round=1, publications=[dict(text="{secret}")]),
    dict(at_round=1, publications=[dict(text="{round.__class__}")]),
    dict(at_round=1, publications=[dict(audience="private", text="leak")]),
    dict(at_round=1, effects=[dict(kind="preference_shift", symbol="X", delta=1)]),
    dict(at_round=1, effects=[dict(kind="fundamental_shift", symbol="X", agents=["A"], delta=1)]),
])
def test_ambiguous_or_unsafe_event_configs_fail(data):
    with pytest.raises(ValueError):
        PortfolioEventConfig(event_id="bad", **data)


def test_duplicate_preferences_and_events_fail():
    value = dict(account_id="A", symbol="X", intercept_minor=100, slope_minor=1, max_shares=5)
    with pytest.raises(ValueError, match="duplicate portfolio"):
        PortfolioConfig(values=[value, value])
