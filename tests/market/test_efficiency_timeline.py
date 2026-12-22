from dataclasses import replace

from quorum.packs.market.efficiency import measure
from quorum.packs.market.efficiency_timeline import timeline
from quorum.packs.market.negotiation import seller_actions
from quorum.runner import build_engine
from tests.market.test_efficiency import configuration, trade


def test_seller_hint_uses_reserved_inventory_and_profitable_lots_only():
    schedule = {
        "side": "sell",
        "symbol": "ACME",
        "lot_size": 2,
        "remaining_lots": 4,
        "next_values_minor": [90, 95, 100, 105],
    }
    ctx = {
        "private_schedules": [schedule],
        "max_action_quantity": 8,
        "assets": [
            {
                "asset_id": "ACME",
                "ticker": "ACME",
                "phase": "continuous",
                "bids": [{"price": 100, "quantity": 6}],
            }
        ],
        "orders": [
            {
                "asset_id": "ACME",
                "side": "sell",
                "status": "open",
                "order_id": "mine",
                "remaining": 4,
            }
        ],
        "account": {"positions": [{"symbol": "ACME", "available_quantity": 0}]},
    }
    (hint,) = seller_actions(ctx)
    assert hint["action"] == {
        "action": "replace",
        "order_id": "mine",
        "quantity": 4,
        "price": 100,
        "symbol": "ACME",
        "time_in_force": "GTC",
    }
    assert hint["seller_surplus_minor_at_visible_bid"] == 30
    ctx["orders"] = []
    assert seller_actions(ctx) == []
    ctx["account"]["positions"][0]["available_quantity"] = 2
    assert seller_actions(ctx)[0]["action"]["quantity"] == 2
    assert seller_actions(ctx)[0]["action"]["time_in_force"] == "IOC"
    schedule["side"] = "buy"
    assert seller_actions(ctx) == []


def test_timeline_distinguishes_unrealized_gains_from_harmful_execution():
    state = build_engine(configuration(buy=(120, 60), sell=(70, 200))).state
    welfare = measure(replace(state, trades=(trade(1), trade(2))))
    report = timeline(state.setup, welfare, [], [], 7, 10)
    _, first, second = report["rows"]
    assert first["gain_minor"] == 50 and first["foregone_minor"] == 0
    assert second["gain_minor"] == -140 and second["foregone_minor"] == 140
    assert second["fields"]["Efficiency contribution (percentage points)"] == -280
    assert report["missed_holds"] is None
    assert report["remaining_attainable_minor"] == 0


def test_opportunity_requires_the_visible_bid_to_survive_until_arrival():
    from quorum.core.contracts import CommandEnvelope, Phase
    from quorum.packs.market.efficiency_timeline import apply_order, opportunity
    from quorum.packs.market.types import Cancel, Submit

    state = build_engine(configuration()).state
    command = CommandEnvelope(
        command_id="bid",
        actor_id="buyer",
        sequence=1,
        due_time_us=1,
        kind="market.submit",
        phase=Phase.ACTION,
        causal_id=None,
        payload=Submit(symbol="ACME", side="buy", quantity=2, price=100),
    )
    before = apply_order(state, command)
    cancelled = apply_order(
        before,
        replace(
            command,
            command_id="cancel",
            kind="market.cancel",
            payload=Cancel(order_id="bid"),
            due_time_us=2,
        ),
    )
    ctx = {
        "actor_id": "seller",
        "market_time_us": 1,
        "orders": [],
        "max_action_quantity": 2,
        "assets": [{"asset_id": "ACME", "ticker": "ACME", "bids": [{"price": 100, "quantity": 2}]}],
        "account": {"positions": [{"symbol": "ACME", "available_quantity": 2}]},
        "private_schedules": [{"side": "sell", "remaining_lots": 2, "next_values_minor": [70, 90]}],
    }
    assert opportunity(before, before, ctx, 3) == (2, 2)
    assert opportunity(before, cancelled, ctx, 3) == (2, 0)
    ctx["account"]["positions"][0]["available_quantity"] = 0
    assert opportunity(before, before, ctx, 3) == (0, 0)
