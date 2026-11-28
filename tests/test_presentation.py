from types import SimpleNamespace

import pytest

from quorum.core.presentation import ScenarioPresentation
from quorum.experiments.e1.plugin import E1Plugin
from quorum.packs.market.plugin import MarketPlugin
from quorum.packs.toy_transfer.plugin import ToyPlugin
from quorum.services.presentation import presentation_for


def test_pack_presentation_is_versioned_and_optional(monkeypatch):
    assert E1Plugin().presentation().summary_artifact == "experiment_metrics.json"
    assert ToyPlugin().presentation().metrics[0].units == "toy units"
    assert MarketPlugin().presentation().event_labels["market.trade"] == "Trade"
    experiment = {"scenario": "custom", "scenario_version": "2"}
    run = {"config_json": {"scenario": "custom"}}
    description = ScenarioPresentation(title="Custom question", question="Custom meaning", scenario_versions=("2",))
    plugin = SimpleNamespace(presentation=lambda: description)
    monkeypatch.setattr("quorum.services.presentation.load_plugin", lambda name: plugin)
    assert presentation_for(experiment, [run]) == (plugin, description)
    assert presentation_for({**experiment, "scenario_version": "1"}, [run]) == (None, None)
    assert presentation_for(experiment, [{"config_json": {"scenario": "other"}}]) == (None, None)


def test_e1_nested_market_series_is_pack_owned():
    plugin = E1Plugin()
    config = {"scenario_params": {"market": {"instruments": [{"symbol": "ABC", "currency": "USD"}]}}}
    assert plugin.series(config)[0].key == "market.price:ABC"
    sample = {"type": "quorum.packs.market.types.PriceSample", "version": 1,
              "fields": {"time_us": 1, "symbol": "ABC", "price": 105, "volume": 3}}
    market = {"type": "quorum.packs.market.types.MarketState", "version": 1,
              "fields": {"samples": {"tuple": [sample]}}}
    snapshot = {"fields": {"state": {"type": "quorum.experiments.e1.scenario.State", "version": 1, "fields": {"market": market}}}}
    assert plugin.series_points(snapshot, "market.price:ABC") == [{"time_us": 1, "value": 105}]
    assert plugin.series_points({"fields": {"state": market}}, "market.price:ABC") is None


def test_presentation_rejects_ambiguous_metadata():
    from quorum.core.presentation import Description
    item = Description(key="same", label="Name", description="Meaning")
    with pytest.raises(ValueError, match="unique"):
        ScenarioPresentation(title="Title", question="Question", conditions=(item, item))
    with pytest.raises(ValueError, match="versions"):
        ScenarioPresentation(title="Title", question="Question", scenario_versions=())
