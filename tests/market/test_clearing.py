from dataclasses import replace

import pytest
from test_matching import engine, run, schedule, submit

from quorum.core.contracts import Phase, ScheduledRequest
from quorum.packs.market import clearing
from quorum.packs.market.types import Cancel, Settle

CALENDAR = {"mode": "continuous", "session_length_us": 100, "opening_auction_us": 10,
            "closing_auction_us": 10, "closed_us": 20}


def advance(e, before):
    while e.scheduler.peek() and e.scheduler.peek().due_time_us < before:
        e.step()


def test_fee_golden_and_explicit_same_time_settlement():
    e = engine(clearing={"maker_fee_bps": 10, "taker_fee_bps": 10, "fee_version": "golden"})
    submit(e, "A", "sell", 3)
    submit(e, "C", "buy", 3)
    e.step()
    e.step()
    before = e.state
    assert before.accounts[2].cash == 1000000 and before.accounts[2].economic_cash == 969970
    assert before.accounts[0].cash == 1000000 and before.accounts[0].economic_cash == 1029970
    assert before.accounts[2].positions[0].quantity == 10
    assert before.accounts[2].positions[0].economic_quantity == 13
    assert before.obligations[0].status == "pending"
    assert e.scheduler.peek().kind == "market.settle"
    assert e.scheduler.peek().phase == Phase.ACTION and e.scheduler.peek().due_time_us == 0
    state = run(e)
    assert state.accounts[2].cash == 969970
    assert state.accounts[0].cash == 1029970
    assert state.accounts[-1].account_id == "__fees" and state.accounts[-1].cash == 60
    assert state.obligations[0].fee_version == "golden" and state.obligations[0].status == "settled"
    assert all(a.cash_payable == a.cash_receivable == 0 for a in state.accounts)


def test_lag_one_skips_nontrading_day_and_settles_once_before_session():
    e = engine(clearing={"settlement_lag_sessions": 1},
               calendar={**CALENDAR, "mode": "sessions", "nontrading_days": [1]}, end_time=241)
    submit(e, "A", "sell", 3, 9900, time=1)
    submit(e, "C", "buy", 3, 10100, time=2)
    advance(e, 240)
    assert e.state.obligations[0].due_time_us == 240
    assert e.state.accounts[2].cash == 1000000
    assert e.state.accounts[2].positions[0].economic_quantity == 13
    obligation = e.state.obligations[0]
    e.scheduler.schedule(ScheduledRequest(due_time_us=240, phase=Phase.CONTROL, kind="market.settle",
                                          payload=Settle(obligation_id=obligation.obligation_id)))
    state = run(e)
    assert state.accounts[2].cash == 970000 and state.accounts[2].positions[0].quantity == 13
    settled = [v for v in e.events if v.kind == "market.settled"]
    assert len(settled) == 1 and settled[0].time_us == 240
    at_due = [c for c in e.commits if c.command.due_time_us == 240]
    assert at_due[0].command.kind == "market.settle"


def test_unsettled_proceeds_and_purchased_shares_cannot_be_reused():
    e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR, end_time=119)
    submit(e, "A", "sell", 3, time=1)
    submit(e, "C", "buy", 3, time=1)
    submit(e, "A", "buy", 101, time=2)  # Requires unsettled sale proceeds.
    submit(e, "C", "sell", 11, time=2)  # Owns 10 settled, 13 economically.
    state = run(e)
    assert len(state.orders) == 2 and len(state.trades) == 1
    assert len([v for v in e.events if v.kind == "rejected"]) == 2
    assert state.accounts[0].cash_receivable == 30000
    assert state.accounts[2].cash_payable == state.accounts[2].reserved_cash == 30000
    assert state.accounts[0].positions[0].payable == state.accounts[0].positions[0].reserved == 3


def test_partial_fill_cancel_keeps_settlement_resources_reserved():
    e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR, end_time=119)
    submit(e, "A", "sell", 3, time=1)
    buy = submit(e, "C", "buy", 5, 10100, time=1)
    schedule(e, "C", Cancel(order_id=buy.command_id), 2)
    state = run(e)
    assert state.accounts[2].reserved_cash == state.accounts[2].cash_payable == 30000
    assert state.orders[-1].remaining == 0 and state.orders[-1].status == "cancelled"


def test_rounding_is_per_execution_and_reserve_covers_fragmented_fills():
    e = engine(clearing={"maker_fee_bps": 1, "taker_fee_bps": 1})
    submit(e, "A", "sell", 1, 10001)
    submit(e, "B", "sell", 1, 10001)
    submit(e, "C", "buy", 2, 10001)
    state = run(e)
    assert [t.buyer_fee for t in state.trades] == [2, 2]
    assert state.accounts[2].cash == 979994
    assert state.accounts[-1].cash == 8


def test_auction_uses_auction_rate_on_both_sides():
    e = engine(clearing={"maker_fee_bps": 1, "taker_fee_bps": 2, "auction_fee_bps": 10},
               calendar={"mode": "sessions"})
    submit(e, "A", "sell", 3, 9900)
    submit(e, "C", "buy", 3, 10100)
    state = run(e)
    assert [(t.price, t.buyer_fee, t.seller_fee) for t in state.trades] == [(10000, 30, 30)]
    assert state.accounts[-1].cash == 60


def test_settlement_failure_records_event_without_creating_resources(monkeypatch):
    e = engine()
    submit(e, "A", "sell", 3)
    submit(e, "C", "buy", 3)
    e.step()
    e.step()
    pending = e.state
    def fail(*args, **kwargs):
        raise ValueError("injected clearing failure")
    monkeypatch.setattr(clearing, "settle", fail)
    result = e.run()
    assert result.status == "failed" and "injected clearing failure" in result.error
    assert e.state == pending
    assert e.events[-1].kind == "market.settlement_failed"
    assert e.commits[-1].failure_reason == "settlement_failed: injected clearing failure"


def test_obligation_tampering_is_detected():
    e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR, end_time=119)
    submit(e, "A", "sell", 3)
    submit(e, "C", "buy", 3)
    state = run(e)
    with pytest.raises(ValueError, match="mismatch"):
        e.scenario.assert_invariants(replace(state, obligations=(replace(state.obligations[0], quantity=4),)))
    with pytest.raises(ValueError, match="duplicate"):
        e.scenario.assert_invariants(replace(state, obligations=state.obligations * 2))


@pytest.mark.parametrize("failed", [False, True])
def test_clearing_success_and_terminal_failure_replay_exactly(tmp_path, monkeypatch, failed):
    import socket

    from quorum.core.recording import RunRecorder
    from quorum.core.replay import replay_run
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    if failed:
        def fail(*args, **kwargs):
            raise ValueError("reproducible settlement failure")
        monkeypatch.setattr(clearing, "settle", fail)
    def build(data, models):
        e = engine(clearing={"settlement_lag_sessions": 1, "maker_fee_bps": 10, "taker_fee_bps": 10},
                   calendar=CALENDAR, end_time=121)
        submit(e, "A", "sell", 3)
        submit(e, "C", "buy", 3)
        return e
    original = build({}, ())
    path = tmp_path / "recorded"
    RunRecorder(path, original, {}).finish()
    replayed = replay_run(path, original.registry.codec, build)
    assert replayed.run() == original.run()
    assert replayed.commits == original.commits
    assert replayed.run().status == ("failed" if failed else "completed")


def test_system_settlement_cannot_be_invoked_by_actor():
    e = engine(clearing={"settlement_lag_sessions": 1}, calendar=CALENDAR, end_time=119)
    submit(e, "A", "sell", 3)
    submit(e, "C", "buy", 3)
    e.step()
    e.step()
    obligation = e.state.obligations[0]
    e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION, actor_id="C",
        kind="market.settle", payload=Settle(obligation_id=obligation.obligation_id)))
    state = run(e)
    assert state.obligations[0].status == "pending"
    assert state.accounts[2].cash == 1000000
    assert e.events[-1].kind == "rejected"


@pytest.mark.parametrize("rates", [{"maker_fee_bps": -1}, {"taker_fee_bps": 10001},
                                  {"auction_fee_bps": True}, {"settlement_lag_sessions": -1}])
def test_invalid_clearing_configuration_rejected(rates):
    with pytest.raises(ValueError):
        engine(clearing=rates)
