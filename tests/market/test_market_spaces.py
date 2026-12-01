import pytest

from quorum.core.spaces import SpaceItem
from quorum.packs.market.agents import observations
from quorum.packs.market.config import MarketConfig
from quorum.packs.market.spaces import validate_feeds
from quorum.packs.market.types import PrivateValues
from quorum.runner import build_engine
from tests.market.test_efficiency import configuration, with_spaces
from tests.market.test_feeds_agents import delivered


def test_market_space_delay_no_legacy_bypass_and_no_private_leakage():
    cfg = with_spaces(configuration().model_dump(), delay=5)
    engine = build_engine(cfg)
    assert engine.run().status == "completed"
    trusted = validate_feeds(cfg, MarketConfig.model_validate(cfg.scenario_params))
    for actor in ("buyer", "seller"):
        assert observations(delivered(engine, actor, 4), trusted) == (None, None)
        view = delivered(engine, actor, 5)
        public, private = observations(view, trusted)
        assert public is not None and private.account.account_id == actor
        items = view.public_data + view.private_data
        assert all(isinstance(v, SpaceItem) for v in items)
        own = [v.payload for v in items if isinstance(v.payload, PrivateValues)]
        assert own and all(s.account_id == actor for v in own for s in v.schedules)
    assert delivered(engine, "outsider", 30).private_data == ()
    assert delivered(engine, "outsider", 30).public_data == ()


@pytest.mark.parametrize("change", [
    lambda d: d["engine"]["information_spaces"]["routes"].append({
        "route_id": "leak", "source": "source_buyer", "destination": "public"}),
    lambda d: d["engine"]["information_spaces"]["spaces"][1].update(writers=["seller"]),
    lambda d: d["scenario_params"].update(data={"private_latency_us": 5}),
    lambda d: d["scenario_params"]["information_space_feeds"].update(private_sources={}),
    lambda d: d["engine"].update(information_spaces=None),
])
def test_invalid_space_bindings_are_rejected(change):
    from quorum.core.config import RunConfig

    raw = configuration().model_dump()
    change(raw)
    with pytest.raises(ValueError):
        build_engine(RunConfig.model_validate(raw))


def test_same_timestamp_public_updates_and_late_value_signals():
    from dataclasses import replace

    from quorum.core.contracts import AgentView
    from quorum.packs.market.agents import FundamentalOptions, MarketPolicy
    from quorum.packs.market.config import MarketModelConfig
    from quorum.packs.market.data import private_snapshot, public_snapshot
    from quorum.packs.market.types import ValueSignal
    from tests.market.test_feeds_agents import config, context

    engine = build_engine(config())
    old = public_snapshot(engine.state, 10)
    new = replace(old, assets=(replace(old.assets[0], last_price=10100),))
    private = private_snapshot(engine.state, "A")
    stale = ValueSignal(time_us=1, values=(replace(engine.state.fundamentals[0], price=9900),))
    fresh = ValueSignal(time_us=10, values=(replace(engine.state.fundamentals[0], price=10200),))
    view = AgentView(actor_id="A", as_of_time_us=20, public_data=(old, new), private_data=(private, fresh, stale))
    assert observations(view)[0] == new
    policy = MarketPolicy("fundamental", FundamentalOptions(), "test", MarketModelConfig())
    assert policy.decide(view, context(2))[0].payload.side == "buy"


@pytest.mark.parametrize("held", [False, True])
def test_command_receipts_follow_private_space_delay_and_holds(held):
    from quorum.core.agents import CommandReceipt
    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.core.observers import HoldRequest
    from quorum.packs.market.spaces import payloads
    from quorum.packs.market.types import Cancel

    cfg = with_spaces(configuration().model_dump(), delay=5)
    engine = build_engine(cfg)
    engine.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION,
        kind="market.cancel", actor_id="buyer", client_action_id="missing-order",
        payload=Cancel(order_id="missing")))
    while not any(p.item.kind == "core.receipt" and p.item.space_id == "private_buyer"
                  for p in engine.spaces.projections):
        assert engine.step()
    item = next(p.item for p in engine.spaces.projections
                if p.item.kind == "core.receipt" and p.item.space_id == "private_buyer")
    assert item.visible_at == 7
    if held:
        engine.scheduler.schedule(ScheduledRequest(due_time_us=3, phase=Phase.MODERATION,
            kind="core.hold", payload=HoldRequest(message_id=item.item_id)))
    assert engine.run().status == "completed"
    trusted = validate_feeds(cfg, MarketConfig.model_validate(cfg.scenario_params))
    def receipts(actor, time):
        return [v for v in payloads(delivered(engine, actor, time), trusted) if isinstance(v, CommandReceipt)]
    assert not receipts("buyer", 6)
    assert not receipts("seller", 29)
    assert not any(isinstance(e.message.payload, CommandReceipt) for e in engine.delivery.entries)
    assert bool(receipts("buyer", 7)) is not held
    if not held:
        assert receipts("buyer", 7)[0].accepted is False


def test_receipt_only_route_cannot_leak_to_another_actor():
    from quorum.core.config import RunConfig

    raw = configuration().model_dump()
    raw["engine"]["information_spaces"]["routes"].append({
        "route_id": "receipt-leak", "source": "source_buyer", "destination": "public", "kinds": ["core.receipt"]})
    with pytest.raises(ValueError, match="expose another"):
        build_engine(RunConfig.model_validate(raw))



def test_pending_receipt_survives_checkpoint_and_replay():
    from quorum.core.agents import CommandReceipt
    from quorum.packs.market.spaces import payloads
    from quorum.services.checkpoints import capture, decision_boundary, restore

    raw = configuration().model_dump()
    raw["engine"]["decision_interval_us"] = 2
    raw["actors"][0].update(policy="scripted", params={"orders": [
        {"decision_index": 3, "symbol": "ACME", "side": "buy", "quantity": 1,
         "price": 100, "time_in_force": "GTC"}]})
    cfg = with_spaces(raw, delay=5)
    engine = build_engine(cfg)
    decision_boundary(engine, 5)
    assert any(e.status == "pending" and isinstance(e.message.payload, SpaceItem)
               and isinstance(e.message.payload.payload, CommandReceipt) for e in engine.delivery.entries)
    restored = restore(capture(engine, cfg))
    assert restored.snapshot() == engine.snapshot()
    assert restored.run() == engine.run()
    assert restored.commits == engine.commits
    trusted = validate_feeds(cfg, MarketConfig.model_validate(cfg.scenario_params))
    receipts = [v for v in payloads(delivered(restored, "buyer", 29), trusted) if isinstance(v, CommandReceipt)]
    assert receipts and receipts[0].accepted
