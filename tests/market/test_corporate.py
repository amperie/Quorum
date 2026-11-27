from pathlib import Path

import pytest
from test_clearing import CALENDAR, advance
from test_matching import engine, run, schedule, submit

from quorum.core.config import RunConfig, load_config
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.packs.market.types import DividendRecord, PayClaim, Submit
from quorum.runner import build_engine


def action(kind, time=2, **extra):
    return {"kind": kind, "action_id": kind + "-1", "symbol": "ACME", "time_us": time, **extra}


def test_dividend_record_uses_economic_ownership_before_trade_settlement():
    dividend = action("dividend_record", issuer_id="D", amount_per_share=100, pay_time_us=3)
    e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR,
               corporate_actions=[dividend], end_time=121)
    submit(e, "A", "sell", 3, time=1)
    submit(e, "C", "buy", 3, time=1)
    advance(e, 3)
    entitlements = {v.account_id: v.quantity for v in e.state.entitlements}
    assert entitlements == {"A": 7, "B": 10, "C": 13, "D": 10}
    assert e.state.accounts[3].cash_payable == 3000  # Own dividend nets to zero.
    state = run(e)
    assert state.accounts[0].cash == 1030700
    assert state.accounts[2].cash == 971300
    assert state.accounts[3].cash == 997000
    assert len(state.cash_claims) == 3 and all(c.status == "paid" for c in state.cash_claims)
    assert all(a.cash_payable == a.cash_receivable == 0 for a in state.accounts)


def test_duplicate_record_and_payment_do_not_pay_twice():
    dividend = action("dividend_record", issuer_id="D", amount_per_share=100, pay_time_us=3)
    e = engine(corporate_actions=[dividend], end_time=10)
    e.scheduler.schedule(ScheduledRequest(due_time_us=2, phase=Phase.CONTROL, kind="market.dividend_record",
        payload=DividendRecord(**{k: v for k, v in dividend.items() if k not in {"time_us", "kind"}})))
    advance(e, 3)
    claim = e.state.cash_claims[0]
    e.scheduler.schedule(ScheduledRequest(due_time_us=3, phase=Phase.CONTROL, kind="market.pay_claim",
                                          payload=PayClaim(claim_id=claim.claim_id)))
    state = run(e)
    assert len(state.entitlements) == 4 and len(state.cash_claims) == 3
    assert state.accounts[3].cash == 997000
    assert len([v for v in e.events if v.kind == "market.claim_paid"]) == 3


def test_split_transforms_pending_shares_not_cash_and_cancels_dormant_orders():
    e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR,
               corporate_actions=[action("split", ratio=2)], end_time=121)
    submit(e, "A", "sell", 3, time=1)
    submit(e, "C", "buy", 3, time=1)
    submit(e, "B", "sell", 2, 11000, time=1)
    schedule(e, "D", Submit(symbol="ACME", side="buy", price=11000, quantity=1,
                           order_type="stop_limit", stop_price=10900), time=1)
    advance(e, 120)
    before = e.state
    assert before.instruments[0].issued_shares == 80
    assert before.statuses[0].reference_price == before.statuses[0].last_price == 5000
    assert before.accounts[2].positions[0].quantity == 20
    assert before.accounts[2].positions[0].economic_quantity == 26
    assert before.obligations[0].quantity == 6 and before.obligations[0].notional == 30000
    assert all(o.status == "cancelled" for o in before.orders[2:])
    state = run(e)
    assert state.accounts[2].cash == 970000 and state.accounts[2].positions[0].quantity == 26
    assert state.accounts[0].positions[0].quantity == 14
    assert state.trades[0].quantity == 3 and state.trades[0].price == 10000  # History is immutable.


def test_split_reference_rounds_down_and_records_rounding():
    e = engine(corporate_actions=[action("split", ratio=3)])
    state = run(e)
    assert state.statuses[0].reference_price == state.statuses[0].last_price == 3333
    assert state.instruments[0].issued_shares == 120
    event = next(v.payload for v in e.events if v.kind == "market.corporate")
    assert "10000->3333" in event.detail and "floor" in event.detail


def test_delisting_redeems_economic_owners_and_keeps_trade_cash_due():
    e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR,
               corporate_actions=[action("delist", issuer_id="D", redemption_price=10000)], end_time=121)
    submit(e, "A", "sell", 3, time=1)
    submit(e, "C", "buy", 3, time=1)
    submit(e, "B", "buy", 1, 9900, time=1)
    submit(e, "B", "buy", 1, time=3)
    advance(e, 120)
    state = e.state
    assert state.statuses[0].phase == "delisted"
    assert state.instruments[0].issued_shares == 0
    assert all(p.economic_quantity == p.quantity == 0 for a in state.accounts for p in a.positions)
    assert state.obligations[0].status == "pending" and state.obligations[0].due_time_us == 120
    assert state.obligations[0].notional == 30000 and state.obligations[0].deliver_quantity == 0
    state = run(e)
    assert state.accounts[0].cash == state.accounts[2].cash == 1100000
    assert state.accounts[3].cash == 700000
    assert len(state.orders) == 3 and state.orders[2].status == "cancelled"


def test_ticker_change_keeps_asset_identity_and_rejects_old_ticker():
    e = engine(corporate_actions=[action("symbol_change", new_symbol="NEW")])
    submit(e, "A", "sell", 2, time=1)
    submit(e, "C", "buy", 1, time=3)  # Old ticker rejected.
    schedule(e, "C", Submit(symbol="NEW", side="buy", price=10000, quantity=1), time=3)
    state = run(e)
    assert state.instruments[0].symbol == "ACME" and state.instruments[0].ticker == "NEW"
    assert len(state.trades) == 1 and state.trades[0].symbol == "ACME"
    assert len([v for v in e.events if v.kind == "rejected"]) == 1


def test_unfunded_distribution_fails_atomically():
    e = engine(corporate_actions=[action("dividend_record", issuer_id="D",
                                        amount_per_share=100000, pay_time_us=3)])
    result = e.run()
    assert result.status == "failed" and "negative" in result.error
    assert not e.state.cash_claims and not e.state.entitlements
    assert all(a.cash == 1000000 for a in e.state.accounts)
    assert e.events[-1].kind == "market.corporate_failed"


def test_multiple_assets_share_cash_reservations():
    data = load_config(Path("configs/market/market_cash_single.yaml")).model_dump()
    data["scenario_params"]["instruments"].append({"symbol": "BETA", "reference_price_minor": 10000})
    e = build_engine(RunConfig.model_validate(data))
    schedule(e, "owner", Submit(symbol="ACME", side="buy", price=10000, quantity=6))
    schedule(e, "owner", Submit(symbol="BETA", side="buy", price=10000, quantity=6))
    state = run(e)
    assert len(state.orders) == 1 and state.accounts[0].reserved_cash == 60000
    assert any(v.kind == "rejected" for v in e.events)


def test_configured_status_actions_halt_and_reopen():
    e = engine(corporate_actions=[action("status", phase="halted"),
        {**action("status", time=4, phase="reopen"), "action_id": "reopen-1"}])
    submit(e, "A", "sell", 1, time=3)
    submit(e, "A", "sell", 1, time=5)
    state = run(e)
    assert len(state.orders) == 1 and state.statuses[0].phase == "continuous"


@pytest.mark.parametrize("payload", [
    action("split", ratio=1), action("split", ratio=1.5),
    action("dividend_record", issuer_id="D", amount_per_share=1, pay_time_us=1),
    action("delist", issuer_id="unknown", redemption_price=1),
])
def test_invalid_corporate_config_rejected(payload):
    with pytest.raises(ValueError):
        engine(corporate_actions=[payload])


def test_two_books_match_only_the_requested_asset():
    data = load_config(Path("configs/market/market_cash_single.yaml")).model_dump()
    data["scenario_params"]["instruments"].append({"symbol": "BETA", "reference_price_minor": 10000, "issued_shares": 10})
    data["scenario_params"]["accounts"][0]["positions"]["BETA"] = 10
    data["scenario_params"]["accounts"].append({"account_id": "buyer", "settled_cash": 100000})
    e = build_engine(RunConfig.model_validate(data))
    for symbol in ["ACME", "BETA"]:
        schedule(e, "owner", Submit(symbol=symbol, side="sell", quantity=2, price=10000))
    schedule(e, "buyer", Submit(symbol="BETA", side="buy", quantity=3, price=10000))
    state = run(e)
    assert [(t.symbol, t.quantity) for t in state.trades] == [("BETA", 2)]
    assert state.orders[0].symbol == "ACME" and state.orders[0].remaining == 2
    assert state.accounts[1].positions[0].quantity == 0
    assert state.accounts[1].positions[1].quantity == 2


def test_repeated_action_id_with_changed_payload_fails():
    dividend = action("dividend_record", issuer_id="D", amount_per_share=100, pay_time_us=4)
    e = engine(corporate_actions=[dividend])
    e.scheduler.schedule(ScheduledRequest(due_time_us=3, phase=Phase.CONTROL, kind="market.dividend_record",
        payload=DividendRecord(action_id=dividend["action_id"], symbol="ACME", issuer_id="D",
                               amount_per_share=200, pay_time_us=4)))
    result = e.run()
    assert result.status == "failed" and "different payload" in result.error
    assert len(e.state.entitlements) == 4 and len(e.state.cash_claims) == 3


def test_combined_corporate_actions_replay_with_pending_settlement(tmp_path, monkeypatch):
    import socket

    from quorum.core.recording import RunRecorder
    from quorum.core.replay import replay_run
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    actions = [action("dividend_record", issuer_id="D", amount_per_share=100, pay_time_us=4),
               action("split", time=3, ratio=2),
               action("delist", time=5, issuer_id="D", redemption_price=5000)]
    def build(data, models):
        e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR,
                   corporate_actions=actions, end_time=121)
        submit(e, "A", "sell", 3, time=1)
        submit(e, "C", "buy", 3, time=1)
        return e
    original = build({}, ())
    path = tmp_path / "corporate"
    RunRecorder(path, original, {}).finish()
    assert original.run().status == "completed"
    replayed = replay_run(path, original.registry.codec, build)
    assert replayed.run() == original.run() and replayed.commits == original.commits
    assert all(p.quantity == p.receivable == p.payable == 0 for a in replayed.state.accounts for p in a.positions)
    assert all(o.status == "settled" for o in replayed.state.obligations)
    assert all(c.status == "paid" for c in replayed.state.cash_claims)


def test_order_history_and_execution_roles_survive_replacement():
    from quorum.packs.market.types import Replace
    e = engine()
    sell = submit(e, "A", "sell", 4)
    submit(e, "C", "buy", 2)
    schedule(e, "A", Replace(order_id=sell.command_id, price=10000, quantity=5), time=1)
    submit(e, "B", "buy", 5, time=2)
    state = run(e)
    order = state.orders[0]
    assert order.original_quantity == 4
    assert order.authorized_quantity == order.filled_quantity == 7 and order.remaining == 0
    assert all(t.maker_order_id == sell.command_id and t.taker_order_id == t.buy_order_id for t in state.trades)
    assert all(t.settlement_time_us == t.time_us for t in state.trades)
