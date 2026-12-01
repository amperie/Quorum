from types import SimpleNamespace

import pytest

from quorum.core.presentation import ScenarioPresentation
from quorum.experiments.e1.plugin import E1Plugin
from quorum.packs.market.plugin import MarketPlugin
from quorum.packs.toy_transfer.plugin import ToyPlugin
from quorum.services.presentation import presentation_for


def test_agent_access_lists_empty_and_write_only_spaces_without_hidden_content(monkeypatch):
    from quorum.services.presentation import agent_summary
    monkeypatch.setattr("quorum.services.presentation.load_plugin", lambda _: SimpleNamespace(event_summary=lambda *args: None))
    config = {"scenario": "custom", "engine": {"information_spaces": {"spaces": [
        {"space_id": "shared", "kind": "shared", "readers": ["a", "b"], "writers": []},
        {"space_id": "inbox", "kind": "private", "readers": ["a"], "writers": []},
        {"space_id": "outbox", "kind": "private", "readers": ["b"], "writers": ["a"]},
        {"space_id": "secret", "kind": "private", "readers": ["c"], "writers": []},
    ]}}}
    summary = agent_summary({"actor_id": "a"}, config)
    sections = summary["sections"]
    assert len(sections) == 3
    assert sections[0]["fields"]["Readers"] == "a, b"
    assert sections[1]["fields"]["Recorded messages"] == "0"
    assert sections[2]["fields"]["Access"] == "Write only"
    assert "secret" not in str(summary)


def test_redacted_space_content_surfaces_only_recorded_visible_fields(monkeypatch):
    from quorum.services.presentation import event_summary
    monkeypatch.setattr("quorum.services.presentation.load_plugin", lambda _: SimpleNamespace(event_summary=lambda *args: None))
    encoded = {"type": "quorum.core.spaces.RedactedPayload", "version": 1, "fields": {"fields": {"tuple": [
        {"fields": {"name": "text", "value": "Public update"}},
    ]}}}
    summary = event_summary({"type": "news", "payload_json": {"engine_event": {
        "version": 1, "fields": {"payload": encoded}}}}, {"scenario": "custom"})
    assert summary["fields"] == {"Text": "Public update"}


def test_market_observations_surface_orders_signals_and_announcements():
    from quorum.packs.market.presentation import event_summary
    def record(name, **fields):
        return {"type": "quorum.packs.market.types." + name, "fields": fields}
    snapshot = record("PrivateSnapshot", time_us=10, account=record("Account", cash=20000, reserved_cash=10000),
        orders={"tuple": [record("OwnOrder", order_id="order-1", time_in_force="GTC", side="buy", asset_id="ACME", price=10000, remaining=1, filled_quantity=0, status="open")]})
    signal = record("ValueSignal", time_us=9, values={"tuple": [record("FundamentalValue", symbol="ACME", price=11000)]})
    public = record("PublicSnapshot", time_us=8, announcements={"tuple": [record("PublicAnnouncement", asset_id="ACME", text="Dividend announced")]})
    summary = event_summary("core.agent_view", {"private_data": {"tuple": [snapshot, signal]}, "public_data": {"tuple": [public]}},
        {"scenario_params": {"instruments": [{"symbol": "ACME", "currency": "USD"}]}})
    assert summary.fields["Available cash"] == "$100.00 USD"
    assert "1 remaining" in str(summary.sections)
    assert "order-1" in str(summary.sections) and "GTC" in str(summary.sections)
    assert "$110.00 USD" in str(summary.sections)
    assert "Dividend announced" in str(summary.sections)


@pytest.mark.parametrize("time,horizon,expected", [(0, 5000000, "0.0 seconds"),
    (3000000, 5000000, "3.0 seconds"), (5250000, 6000000, "5.3 seconds"), (30000000, 120000000, "0.5 min"),
    (1800000000, 7200000000, "0.5 h")])
def test_readable_time_uses_run_scale(time, horizon, expected):
    from quorum.core.presentation import readable_time
    assert readable_time(time, horizon) == expected


def test_recorded_market_projections_preserve_proposals_and_unknown_events():
    from pathlib import Path

    from quorum.core.config import load_config
    from quorum.runner import build_engine
    from quorum.services.presentation import event_summary
    config = load_config(Path("configs/market/market_first_trade.yaml"))
    engine = build_engine(config)
    engine.run()
    summaries = [(e.kind, event_summary({"type": e.kind, "payload_json": {
        "engine_event": engine.registry.codec.encode(e)}}, config.model_dump())) for e in engine.events]
    decisions = [s for k, s in summaries if k == "core.decided"]
    assert all(not s["routine"] for s in decisions)
    assert any("No actions proposed" in str(s["items"]) for s in decisions)
    assert any("Submit order" in str(s["items"]) for s in decisions)
    trade = next(s for k, s in summaries if k == "market.trade")
    assert trade["fields"]["Buyer"] == "buyer"
    assert trade["fields"]["Shares"] == "3"
    assert trade["fields"]["Price"] == "$100.00 USD"
    assert any(s and s["routine"] for _, s in summaries)


def test_event_projection_is_optional_and_pack_owned(monkeypatch):
    from quorum.core.presentation import EventSummary
    from quorum.services.presentation import event_summary
    event = {"type": "custom.done", "payload_json": {"engine_event": {
        "version": 1, "fields": {"payload": {"version": 1, "fields": {"count": 2}}}}}}
    plugin = SimpleNamespace(event_summary=lambda kind, payload, config: EventSummary(
        title="Custom result", fields={"Custom count": str(payload["count"])}))
    monkeypatch.setattr("quorum.services.presentation.load_plugin", lambda _: plugin)
    assert event_summary(event, {"scenario": "custom"})["fields"] == {"Custom count": "2"}
    plugin.event_summary = lambda *args: None
    assert event_summary(event, {"scenario": "custom"})["routine"] is False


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


def test_framework_preserves_pack_category_and_author(monkeypatch):
    from quorum.core.presentation import EventSummary
    from quorum.services.presentation import event_summary
    plugin = SimpleNamespace(event_summary=lambda *args: EventSummary(
        title="Injected signal", category="Custom intervention", participants=("author",)))
    monkeypatch.setattr("quorum.services.presentation.load_plugin", lambda _: plugin)
    event = {"type": "core.publish", "payload_json": {"engine_event": {
        "version": 1, "fields": {"payload": {"version": 1, "fields": {
            "recipient_ids": {"tuple": ["reader"]}, "channel": "private"}}}}}}
    result = event_summary(event, {"scenario": "custom"})
    assert result["category"] == "Custom intervention"
    assert result["participants"] == ("author", "reader")
    assert result["scope"] == "Private to reader"


@pytest.mark.parametrize("accepted", [True, False])
def test_generic_action_confirmation_is_readable(accepted, monkeypatch):
    from quorum.services.presentation import event_summary
    monkeypatch.setattr("quorum.services.presentation.load_plugin", lambda _: SimpleNamespace(event_summary=lambda *args: None))
    event = {"type": "core.publish", "payload_json": {"engine_event": {"version": 1,
        "fields": {"payload": {"version": 1, "fields": {"payload": {
            "type": "quorum.core.agents.CommandReceipt", "fields": {"accepted": accepted, "reason": "example"}}}}}}}}
    result = event_summary(event, {"scenario": "custom"})
    assert result["title"] == f"Action {'accepted' if accepted else 'rejected'} confirmation"
    assert result["fields"]["Reason"] == "example"


def test_e1_nested_market_series_is_pack_owned():
    plugin = E1Plugin()
    config = {"scenario_params": {"market": {"instruments": [{"symbol": "ABC", "currency": "USD"}]}}}
    assert plugin.series(config)[0].key == "market.price:ABC"
    assert plugin.series(config)[0].display_divisor == 100
    assert plugin.series(config)[0].display_units == "USD"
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
