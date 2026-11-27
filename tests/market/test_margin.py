import pytest
from test_matching import run, schedule, submit

from quorum.bootstrap import core_registry
from quorum.core.config import EngineConfig
from quorum.core.engine import Engine
from quorum.packs.market import scenario
from quorum.packs.market.config import MarketConfig
from quorum.packs.market.types import Cancel


def margin_engine(bank_cash=1000000, short=True, rates=None, end=100, corporate_actions=None, owned=0, settlement_lag=0):
    config = MarketConfig.model_validate({
        "calendar": {"mode": "continuous", "session_length_us": 100,
                     "opening_auction_us": 10, "closing_auction_us": 10, "closed_us": 20},
        "corporate_actions": corporate_actions or [],
        "clearing": {"settlement_lag_sessions": settlement_lag},
        "instruments": [{"symbol": "ACME", "issued_shares": 20+owned}],
        "accounts": [
            {"account_id": "bank", "settled_cash": bank_cash},
            {"account_id": "lender", "lending_enabled": True, "positions": {"ACME": 20}},
            {"account_id": "A", "settled_cash": 100000, "margin_enabled": True, "positions": {"ACME": owned}},
            {"account_id": "B", "settled_cash": 1000000},
            {"account_id": "C", "settled_cash": 100000, "margin_enabled": True},
        ],
        "broker": {"margin_enabled": True, "short_selling": short, "cash_lender_id": "bank",
                   "recall_grace_us": 5, **(rates or {})},
    })
    registry = core_registry()
    scenario.register(registry)
    # Exercise the registered engine with explicit funded lending contracts.
    return Engine(EngineConfig(end_time_us=end, decision_interval_us=100), registry,
                  "market", scenario.setup(config, 100))


def test_short_requires_finite_borrow_and_preserves_lender_entitlement():
    e = margin_engine()
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    state = run(e)
    lender, borrower, buyer = state.accounts[1:4]
    assert borrower.cash == 200000 and borrower.collateral_cash == 100000
    assert borrower.positions[0].quantity == 0 and borrower.positions[0].borrowed == 10
    assert borrower.positions[0].economic_quantity == -10
    assert lender.positions[0].quantity == 10 and lender.positions[0].economic_quantity == 20
    assert buyer.positions[0].quantity == 10
    assert sum(p.quantity for a in state.accounts for p in a.positions) == 20
    assert sum(p.economic_quantity for a in state.accounts for p in a.positions) == 20


def test_competing_borrowers_cannot_use_same_inventory():
    e = margin_engine()
    submit(e, "A", "sell", 15)
    submit(e, "C", "sell", 15)
    state = run(e)
    assert len(state.orders) == 1 and len(state.stock_loans) == 1
    assert state.stock_loans[0].quantity == state.stock_loans[0].reserved_quantity == 15
    assert state.accounts[1].positions[0].quantity == 5
    assert state.accounts[4].positions[0].borrowed == 0


def test_cancel_returns_unused_borrow():
    e = margin_engine()
    order = submit(e, "A", "sell", 15)
    schedule(e, "A", Cancel(order_id=order.command_id))
    state = run(e)
    assert state.stock_loans[0].quantity == state.stock_loans[0].reserved_quantity == 0
    assert state.accounts[1].positions[0].quantity == 20
    assert state.accounts[2].positions[0].borrowed == state.accounts[2].positions[0].quantity == 0


def test_cash_loan_is_funded_and_initial_margin_is_enforced():
    e = margin_engine()
    submit(e, "lender", "sell", 20)
    submit(e, "A", "buy", 20)
    state = run(e)
    assert state.accounts[0].cash == 900000 and state.accounts[0].loan_receivable == 100000
    assert state.accounts[2].cash == 0 and state.accounts[2].margin_debt == 100000
    assert state.accounts[2].positions[0].quantity == 20
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)
    bad = margin_engine()
    submit(bad, "A", "buy", 21)
    rejected = run(bad)
    assert rejected.orders == () and rejected.cash_loans == ()
    assert rejected.accounts == rejected.setup.accounts


def test_insufficient_cash_lender_capacity_rejects_without_creation():
    e = margin_engine(bank_cash=1)
    submit(e, "A", "buy", 20)
    state = run(e)
    assert state.orders == () and state.cash_loans == ()
    assert state.accounts == state.setup.accounts


def test_shorting_disabled_rejects_unowned_sale():
    e = margin_engine(short=False)
    submit(e, "A", "sell", 1)
    assert run(e).orders == ()


def test_cash_mode_cannot_opt_into_margin_account():
    with pytest.raises(ValueError, match="requires margin"):
        MarketConfig.model_validate({"instruments": [{"symbol": "X"}],
            "accounts": [{"account_id": "A", "margin_enabled": True}]})


def test_daily_interest_is_exact_once_and_keeps_unpaid_debt_explicit():
    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.packs.market.types import Accrue
    e = margin_engine(rates={"interest_annual_bps": 252}, end=121)
    submit(e, "lender", "sell", 20)
    submit(e, "A", "buy", 20)
    e.scheduler.schedule(ScheduledRequest(due_time_us=120, phase=Phase.CONTROL,
        kind="market.accrue", payload=Accrue(day=1)))
    state = run(e)
    assert state.accounts[2].margin_debt == state.accounts[0].loan_receivable == 100010
    assert sum(v.accrued_interest for v in state.cash_loans) == 10
    assert len([v for v in e.events if v.kind == "market.accrued"]) == 1
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)


def test_daily_borrow_fee_is_paid_to_lender_without_cash_creation():
    e = margin_engine(rates={"borrow_fee_annual_bps": 252}, end=121)
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    state = run(e)
    assert state.stock_loans[0].accrued_fees == 10
    assert state.accounts[1].cash == 10 and state.accounts[2].cash == 199990
    assert state.accounts[2].margin_debt == state.accounts[1].loan_receivable == 0
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)


@pytest.mark.parametrize("liquidity", [True, False])
def test_lender_recall_schedules_protected_buy_in_after_grace(liquidity):
    from test_clearing import advance

    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.packs.market.types import Recall
    e = margin_engine()
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    advance(e, 1)
    loan = e.state.stock_loans[0]
    e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION, actor_id="lender",
        kind="market.recall", payload=Recall(loan_id=loan.loan_id)))
    if liquidity:
        submit(e, "lender", "sell", 10, time=2)
    state = run(e)
    assert state.stock_loans[0].recalled_at == 1
    if liquidity:
        assert state.stock_loans[0].quantity == 0 and state.accounts[2].positions[0].borrowed == 0
        assert state.trades[-1].time_us == 6 and state.trades[-1].buyer == "A"
        assert state.accounts[2].account_status == "active"
    else:
        assert state.stock_loans[0].quantity == 10 and len(state.trades) == 1
        assert state.accounts[2].account_status == "restricted"
        assert any(v.kind == "market.risk_outcome" and v.payload.reason == "liquidation_unfilled" for v in e.events)


def test_no_liquidity_margin_liquidation_defaults_without_fabricated_fills():
    e = margin_engine()
    submit(e, "lender", "sell", 20)
    submit(e, "A", "buy", 20)
    submit(e, "B", "buy", 1, 1000, time=2)  # Conservative bid mark causes a margin breach.
    state = run(e)
    assert state.accounts[2].account_status == "default"
    assert state.accounts[2].positions[0].quantity == 20 and state.accounts[2].margin_debt == 100000
    assert state.accounts[0].loan_receivable == 100000
    assert len(state.trades) == 1
    assert any(v.kind == "market.risk_outcome" and v.payload.reason == "liquidation_unfilled" for v in e.events)
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)


def test_split_and_dividend_transform_loans_and_compensate_lender():
    e = margin_engine(corporate_actions=[
        {"kind": "split", "action_id": "split", "symbol": "ACME", "time_us": 2, "ratio": 2},
        {"kind": "dividend_record", "action_id": "div", "symbol": "ACME", "time_us": 3,
         "issuer_id": "bank", "amount_per_share": 100, "pay_time_us": 4}])
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    state = run(e)
    assert state.stock_loans[0].quantity == 20
    assert state.accounts[2].positions[0].borrowed == 20
    assert state.accounts[1].positions[0].lent == 20
    assert state.accounts[1].positions[0].economic_quantity == 40
    assert state.accounts[1].cash == 4000
    assert state.accounts[2].cash == 198000 and state.accounts[3].cash == 902000
    assert state.accounts[2].collateral_cash == 100000
    assert all(c.status == "paid" for c in state.cash_claims)
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)


def test_delisting_redeems_lender_and_closes_short_liability():
    e = margin_engine(corporate_actions=[{"kind": "delist", "action_id": "end", "symbol": "ACME",
        "time_us": 2, "issuer_id": "bank", "redemption_price": 10000}])
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    state = run(e)
    assert state.stock_loans[0].quantity == 0
    assert all(p.quantity == p.borrowed == p.lent == 0 for a in state.accounts for p in a.positions)
    assert state.accounts[1].cash == 200000
    assert state.accounts[2].cash == 100000 and state.accounts[3].cash == 1000000
    assert state.accounts[2].collateral_cash == 0
    assert state.accounts[0].cash == 800000


def test_unfunded_short_dividend_becomes_explicit_default_claim_not_cash():
    e = margin_engine(bank_cash=1, corporate_actions=[{"kind": "dividend_record", "action_id": "large",
        "symbol": "ACME", "time_us": 2, "issuer_id": "B", "amount_per_share": 50000, "pay_time_us": 3}])
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    state = run(e)
    assert state.accounts[2].account_status == "default"
    assert state.accounts[2].margin_debt > 0
    assert state.accounts[1].cash + state.accounts[1].loan_receivable == 1000000
    assert any(c.status == "defaulted" and c.kind == "manufactured" for c in state.cash_claims)
    assert any(v.kind == "market.claim_defaulted" for v in e.events)
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)


def test_partial_short_fill_then_cancel_returns_only_unused_locate():
    e = margin_engine(owned=2)
    order = submit(e, "A", "sell", 17)
    submit(e, "B", "buy", 3)
    schedule(e, "A", Cancel(order_id=order.command_id), time=1)
    state = run(e)
    assert sum(loan.quantity for loan in state.stock_loans) == 1
    assert state.accounts[1].positions[0].quantity == 19
    assert state.accounts[2].positions[0].economic_quantity == -1
    assert state.accounts[2].cash == 130000 and state.accounts[2].collateral_cash == 10000


def test_insufficient_short_replacement_preserves_original_locate():
    from quorum.packs.market.types import Replace
    e = margin_engine()
    order = submit(e, "A", "sell", 15)
    schedule(e, "A", Replace(order_id=order.command_id, price=10000, quantity=30), time=1)
    state = run(e)
    assert state.orders[0].remaining == 15
    assert len(state.stock_loans) == 1 and state.stock_loans[0].reserved_quantity == 15
    assert state.accounts[1].positions[0].quantity == 5


def test_collateral_shortfall_is_visible_and_does_not_create_credit():
    e = margin_engine(bank_cash=1)
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    submit(e, "B", "sell", 1, 50000, time=2)
    state = run(e)
    borrower = state.accounts[2]
    assert borrower.account_status == "default" and borrower.collateral_deficit > 0
    assert borrower.reserved_cash <= borrower.cash
    assert state.accounts[0].cash == 0 and borrower.margin_debt == 1
    assert len(state.trades) == 1
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)


def test_stock_loan_contract_is_private_to_counterparties():
    e = margin_engine()
    submit(e, "A", "sell", 10)
    state = run(e)
    from quorum.packs.market.data import private_snapshot
    loan = state.stock_loans[0]
    assert loan in private_snapshot(state, "lender").stock_loans
    assert loan in private_snapshot(state, "A").stock_loans
    assert loan not in private_snapshot(state, "C").stock_loans


def test_sale_settlement_repays_cash_loan_and_releases_credit():
    e = margin_engine()
    submit(e, "lender", "sell", 20)
    submit(e, "A", "buy", 20)
    submit(e, "A", "sell", 20, time=2)
    submit(e, "B", "buy", 20, time=2)
    state = run(e)
    assert state.accounts[2].margin_debt == state.accounts[0].loan_receivable == 0
    assert state.accounts[0].cash == 1000000 and state.accounts[2].cash == 100000
    assert state.accounts[2].positions[0].quantity == 0


def test_early_accrual_and_unauthorized_recall_rejected():
    from test_clearing import advance

    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.packs.market.types import Accrue, Recall
    e = margin_engine(rates={"borrow_fee_annual_bps": 252})
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    advance(e, 1)
    e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION,
        kind="market.accrue", payload=Accrue(day=1)))
    e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION, actor_id="B",
        kind="market.recall", payload=Recall(loan_id=e.state.stock_loans[0].loan_id)))
    state = run(e)
    assert state.accrued_days == frozenset() and state.stock_loans[0].recalled_at is None
    assert state.stock_loans[0].accrued_fees == 0


@pytest.mark.parametrize("seed", [0, 1])
def test_mixed_margin_order_sequences_reconcile(seed):
    import random
    rng = random.Random(seed)
    e = margin_engine()
    for time in range(20):
        actor = rng.choice(["A", "B", "C"])
        submit(e, actor, rng.choice(["buy", "sell"]), rng.randint(1, 4), rng.randint(9900, 10100), time=time)
    state = run(e)
    assert sum(a.cash for a in state.accounts) == sum(a.cash for a in state.setup.accounts)
    assert sum(p.quantity for a in state.accounts for p in a.positions) == 20
    assert all(a.cash >= a.reserved_cash >= 0 for a in state.accounts)
    assert all(p.quantity >= p.reserved >= 0 for a in state.accounts for p in a.positions)


def test_default_run_replays_exactly_without_network(tmp_path, monkeypatch):
    import socket

    from quorum.core.recording import RunRecorder
    from quorum.core.replay import replay_run
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))
    def build(data, models):
        e = margin_engine()
        submit(e, "lender", "sell", 20)
        submit(e, "A", "buy", 20)
        submit(e, "B", "buy", 1, 1000, time=2)
        return e
    original = build({}, ())
    path = tmp_path / "default"
    RunRecorder(path, original, {}).finish()
    assert original.run().status == "completed" and original.state.accounts[2].account_status == "default"
    replayed = replay_run(path, original.registry.codec, build)
    assert replayed.run() == original.run() and replayed.commits == original.commits


def test_account_permissions_cannot_change_after_reset():
    from dataclasses import replace
    e = margin_engine()
    submit(e, "A", "sell", 10)
    state = run(e)
    accounts = tuple(replace(a, margin_enabled=False) if a.account_id == "A" else a for a in state.accounts)
    with pytest.raises(ValueError, match="permissions changed"):
        e.scenario.assert_invariants(replace(state, accounts=accounts))


def test_recovered_account_can_enter_a_second_liquidation_cycle():
    from dataclasses import replace

    from test_clearing import advance

    from quorum.packs.market import risk

    e = margin_engine()
    # A flat, debt-free account after a completed liquidation must be rearmed.
    e.state = replace(e.state, liquidation_accounts=frozenset({"A"}))
    e.state, pending, outcome = risk.check(e.state, "A", 0, "recovered")
    assert outcome.status == "active" and not pending
    submit(e, "lender", "sell", 20)
    submit(e, "A", "buy", 20)
    advance(e, 1)
    submit(e, "B", "buy", 20, price=6000, time=2)
    advance(e, 3)
    assert sum(c.command.kind == "market.liquidate" for c in e.commits) == 1


def test_maker_does_not_deduct_short_collateral_twice():
    from types import SimpleNamespace

    from quorum.core.contracts import AgentView
    from quorum.packs.market.agents import MakerOptions, MarketPolicy
    from quorum.packs.market.config import MarketModelConfig
    from quorum.packs.market.data import private_snapshot, public_snapshot

    e = margin_engine()
    submit(e, "A", "sell", 10)
    submit(e, "B", "buy", 10)
    state = run(e)
    view = AgentView(actor_id="A", as_of_time_us=10,
        public_data=(public_snapshot(state, 10),), private_data=(private_snapshot(state, "A", 10),))
    policy = MarketPolicy("market_maker", MakerOptions(quantity=10, skew_ticks=0), "run", MarketModelConfig())
    proposals = policy.decide(view, SimpleNamespace(decision_index=1))
    buys = [p.payload for p in proposals if getattr(p.payload, "side", None) == "buy"]
    assert len(buys) == 1 and buys[0].quantity == 10


def test_stop_activation_rechecks_initial_margin_at_new_protection_price():
    from quorum.packs.market.types import Submit

    e = margin_engine()
    stop = schedule(e, "A", Submit(symbol="ACME", side="buy", price=0, quantity=10,
        order_type="stop_market", stop_price=11000))
    submit(e, "lender", "sell", 8)
    submit(e, "A", "buy", 8)
    submit(e, "lender", "sell", 12, price=11000, time=2)
    submit(e, "B", "buy", 1, price=11000, time=2)
    state = run(e)
    assert sum(t.quantity for t in state.trades if t.buyer == "A") == 8
    assert next(o for o in state.orders if o.order_id == stop.command_id).status == "expired"
    assert any(v.kind == "market.order" and v.payload.reason == "activation_risk" for v in e.events)


@pytest.mark.parametrize("covered", [0, 3, 5])
def test_recall_does_not_buy_again_when_cover_is_awaiting_settlement(covered):
    from test_clearing import advance

    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.packs.market.types import Recall

    e = margin_engine(settlement_lag=1, end=121)
    submit(e, "A", "sell", 5)
    submit(e, "B", "buy", 5)
    advance(e, 1)
    loan = e.state.stock_loans[0]
    e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION, actor_id="lender",
        kind="market.recall", payload=Recall(loan_id=loan.loan_id)))
    submit(e, "lender", "sell", 10, time=2)
    if covered:
        submit(e, "A", "buy", covered, time=2)
    state = run(e)
    assert sum(t.quantity for t in state.trades if t.buyer == "A") == 5
    assert state.accounts[2].positions[0].economic_quantity == 0
    assert state.stock_loans[0].quantity == 0


@pytest.mark.parametrize("covered", [0, 3, 5, 10])
def test_multiple_recalls_share_pending_covers_and_replay(tmp_path, monkeypatch, covered):
    import socket

    from quorum.core.contracts import Phase, ScheduledRequest
    from quorum.core.recording import RunRecorder
    from quorum.core.replay import replay_run
    from quorum.packs.market.types import Recall

    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network"))

    def build(data, models):
        e = margin_engine(settlement_lag=1, end=121)
        for index in range(2):
            order = submit(e, "A", "sell", 5)
            submit(e, "B", "buy", 5)
            e.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION, actor_id="lender",
                kind="market.recall", payload=Recall(loan_id=f"{order.command_id}:loan:{index}")))
        submit(e, "lender", "sell", 10, time=2)
        if covered:
            submit(e, "A", "buy", covered, time=2)
        return e

    original = build({}, ())
    path = tmp_path / "recalls"
    RunRecorder(path, original, {}).finish()
    state = run(original)
    assert sum(t.quantity for t in state.trades if t.buyer == "A") == 10
    assert state.accounts[2].positions[0].economic_quantity == 0
    assert all(loan.quantity == 0 for loan in state.stock_loans)
    replayed = replay_run(path, original.registry.codec, build)
    assert replayed.run() == original.run() and replayed.commits == original.commits
