"""Market lifecycles through CLI policies and the public recorded embedding API."""
import pytest
from support import economic, read_json


def market(end=40):
    return {"scenario": "market", "run_id": "market-e2e", "episode_id": "market-e2e",
        "engine": {"end_time_us": end, "decision_interval_us": 10, "max_events": 5000},
        "actors": [], "scenario_params": {
            "instruments": [{"symbol": "ACME", "issued_shares": 20}],
            "accounts": [{"account_id": name, "settled_cash": 100000,
                          "positions": {"ACME": shares}} for name, shares in [("S", 10), ("C", 10), ("B", 0)]] +
                         [{"account_id": "issuer", "settled_cash": 1000000},
                          {"account_id": "bank", "settled_cash": 1000000}],
            "calendar": {"mode": "continuous", "session_length_us": 100,
                         "opening_auction_us": 10, "closing_auction_us": 10, "closed_us": 20}}}


def action(actor, time, kind="submit", id=None, **payload):
    return {"actor": actor, "time": time, "kind": "market." + kind, "payload": payload,
            **({"id": id} if id else {})}


def order(actor, time, side, quantity, price=10000, **fields):
    identity = fields.pop("id", None)
    return action(actor, time, id=identity, symbol="ACME", side=side, quantity=quantity, price=price, **fields)


def execute(e2e, cfg, actions):
    run = e2e.run({"config": cfg, "actions": actions}, driver=True)
    state = run.codec.loads((run.path / "final-state.json").read_text(encoding="utf-8"))
    ledger = run.ledger()
    for account in state.accounts:
        assert economic(ledger, account.account_id, "cash") == account.economic_cash
        for position in account.positions:
            assert economic(ledger, account.account_id, "shares:" + position.symbol) == position.economic_quantity
    trades = run.csv("trades.csv")
    assert sum(int(t["quantity"]) for t in trades) == sum(t.quantity for t in state.trades)
    assert len(run.csv("orders.csv")) == len(state.orders)
    return run, state, ledger


def test_cli_policy_arrivals_price_time_priority_and_fees(e2e):
    cfg = market()
    cfg["scenario_params"]["clearing"] = {"maker_fee_bps": 100, "taker_fee_bps": 200}
    cfg["actors"] = [{"actor_id": actor, "policy": "scripted", "latency_us": 1,
        "params": {"orders": [{"decision_index": index, "symbol": "ACME", "side": side,
                               "quantity": quantity, "price": 10000, "time_in_force": "GTC"}]}}
        for actor, index, side, quantity in [("S", 0, "sell", 2), ("C", 1, "sell", 2), ("B", 2, "buy", 3)]]
    run = e2e.run(cfg)
    trades = run.csv("trades.csv")
    assert [(t["seller"], int(t["quantity"]), int(t["price"])) for t in trades] == [("S", 2, 10000), ("C", 1, 10000)]
    assert all(int(t["time_us"]) == 21 for t in trades)
    ledger = run.ledger()
    assert economic(ledger, "B", "cash") == 69400
    assert economic(ledger, "S", "cash") == 119800
    assert economic(ledger, "C", "cash") == 109900
    assert economic(ledger, "__fees", "cash") == 900
    assert economic(ledger, "B", "shares:ACME") == 3
    diagnostics = read_json(run.path / "market_metrics.json")
    assert diagnostics["assets"]["ACME"]["trade_count"] == 2


@pytest.mark.parametrize("quantity,first", [(1, "S"), (3, "C")])
def test_replace_priority_and_cancel_authorization(e2e, quantity, first):
    run, state, _ = execute(e2e, market(), [order("S", 0, "sell", 2, id="sell"),
        order("C", 1, "sell", 2), action("B", 2, "cancel", order_id="@sell"),
        action("S", 3, "replace", order_id="@sell", price=10000, quantity=quantity),
        order("B", 4, "buy", 1), action("S", 5, "cancel", order_id="@sell")])
    assert len(state.trades) == 1 and state.trades[0].seller == first
    assert any(c.command.actor_id == "B" and c.command.kind == "market.cancel" and not c.outcome.accepted for c in run.commits)
    assert not any(o.account_id == "S" and o.status == "open" for o in state.orders)


@pytest.mark.parametrize("tif,filled", [("IOC", 2), ("FOK", 0)])
def test_immediate_order_semantics_and_reserve_release(e2e, tif, filled):
    _, state, _ = execute(e2e, market(), [order("S", 0, "sell", 2),
        order("B", 1, "buy", 3, time_in_force=tif)])
    assert sum(t.quantity for t in state.trades) == filled
    buyer = next(a for a in state.accounts if a.account_id == "B")
    assert buyer.reserved_cash == 0 and buyer.cash == 100000-filled*10000


@pytest.mark.parametrize("cancel", [False, True])
def test_stop_trigger_latency_and_cancellation_race(e2e, cancel):
    cfg = market()
    cfg["scenario_params"]["broker"] = {"gateway_latency_us": 5}
    actions = [order("B", 0, "buy", 1, 10100, order_type="stop_limit", stop_price=10000, id="stop"),
               order("S", 1, "sell", 2), order("C", 2, "buy", 1)]
    if cancel:
        actions.append(action("B", 3, "cancel", order_id="@stop"))
    run, state, _ = execute(e2e, cfg, actions)
    assert [(t.buyer, t.time_us) for t in state.trades] == ([("C", 2)] if cancel else [("C", 2), ("B", 7)])
    assert any(e.kind == "market.stop_triggered" and e.time_us == 2 for e in run.events)


def test_opening_auction_day_expiry_and_gtc_survival(e2e):
    cfg = market(end=121)
    cfg["scenario_params"]["calendar"]["mode"] = "sessions"
    _, state, _ = execute(e2e, cfg, [order("S", 1, "sell", 2, 9900), order("B", 2, "buy", 2, 10100),
        order("B", 15, "buy", 1, 9700, time_in_force="DAY"), order("C", 15, "buy", 1, 9800)])
    assert [(t.quantity, t.price, t.time_us) for t in state.trades] == [(2, 10000, 10)]
    assert next(o for o in state.orders if o.price == 9700).status == "expired"
    assert next(o for o in state.orders if o.price == 9800).status == "open"


@pytest.mark.parametrize("end,settled", [(120, False), (121, True)])
def test_settlement_boundary_preserves_economic_ownership(e2e, end, settled):
    cfg = market(end)
    cfg["scenario_params"]["clearing"] = {"settlement_lag_sessions": 1}
    _, state, ledger = execute(e2e, cfg, [order("S", 0, "sell", 2), order("B", 1, "buy", 2)])
    obligation, = state.obligations
    assert obligation.due_time_us == 120
    assert obligation.status == ("settled" if settled else "pending")
    buyer = next(a for a in state.accounts if a.account_id == "B")
    assert buyer.positions[0].quantity == (2 if settled else 0)
    assert buyer.positions[0].receivable == (0 if settled else 2)
    assert economic(ledger, "B", "shares:ACME") == 2
    assert economic(ledger, "B", "cash") == 80000


def test_corporate_lifecycle_dividend_split_rename_and_redemption(e2e):
    cfg = market(60)
    cfg["scenario_params"]["corporate_actions"] = [
        {"action_id": "div", "kind": "dividend_record", "symbol": "ACME", "time_us": 10,
         "issuer_id": "issuer", "amount_per_share": 100, "pay_time_us": 15},
        {"action_id": "split", "kind": "split", "symbol": "ACME", "time_us": 20, "ratio": 2},
        {"action_id": "rename", "kind": "symbol_change", "symbol": "ACME", "time_us": 25, "new_symbol": "NEW"},
        {"action_id": "redeem", "kind": "delist", "symbol": "ACME", "time_us": 50,
         "issuer_id": "issuer", "redemption_price": 6000}]
    _, state, ledger = execute(e2e, cfg, [order("S", 0, "sell", 2), order("B", 1, "buy", 2)])
    assert state.instruments[0].ticker == "NEW" and state.instruments[0].issued_shares == 0
    assert all(a.positions[0].economic_quantity == 0 for a in state.accounts)
    assert all(claim.status == "paid" for claim in state.cash_claims)
    for owner, cash in {"S": 216800, "B": 104200, "C": 221000, "issuer": 758000}.items():
        assert economic(ledger, owner, "cash") == cash


@pytest.mark.parametrize("cover", [0, 3, 5])
def test_finite_stock_borrow_recall_and_pending_cover(e2e, cover):
    cfg = market(121)
    params = cfg["scenario_params"]
    params["accounts"][0]["lending_enabled"] = True
    params["accounts"][2]["margin_enabled"] = True
    params["broker"] = {"margin_enabled": True, "short_selling": True, "cash_lender_id": "bank", "recall_grace_us": 5}
    params["clearing"] = {"settlement_lag_sessions": 1}
    actions = [order("B", 0, "sell", 5, id="short"), order("C", 1, "buy", 5), order("S", 2, "sell", 5)]
    if cover:
        actions.append(order("B", 3, "buy", cover))
    actions.append(action("S", 4, "recall", loan_id="@short:loan:0"))
    _, state, ledger = execute(e2e, cfg, actions)
    assert sum(t.quantity for t in state.trades if t.buyer == "B") == 5
    assert all(loan.quantity == 0 for loan in state.stock_loans)
    assert economic(ledger, "B", "shares:ACME") == 0
    assert economic(ledger, "B", "cash") == 100000


def test_funded_cash_margin_loan_is_conserved(e2e):
    cfg = market()
    params = cfg["scenario_params"]
    params["accounts"][0]["positions"]["ACME"] = 20
    params["accounts"][1]["positions"]["ACME"] = 0
    params["accounts"][2]["margin_enabled"] = True
    params["broker"] = {"margin_enabled": True, "cash_lender_id": "bank"}
    _, state, ledger = execute(e2e, cfg, [order("S", 0, "sell", 20), order("B", 1, "buy", 20)])
    buyer = next(a for a in state.accounts if a.account_id == "B")
    bank = next(a for a in state.accounts if a.account_id == "bank")
    assert buyer.margin_debt == bank.loan_receivable == 100000
    assert bank.cash == 900000 and buyer.cash == 0
    assert economic(ledger, "B", "shares:ACME") == 20


def test_invalid_orders_do_not_spend_resources_or_create_trades(e2e):
    run, state, ledger = execute(e2e, market(), [order("B", 0, "sell", 1),
        order("B", 1, "buy", 11), order("S", 2, "sell", 1, 10000, id="sell"),
        order("B", 3, "buy", 1, post_only=True), order("B", 4, "buy", 1, 0)])
    assert not state.trades and len(state.orders) == 1
    assert sum(not c.outcome.accepted for c in run.commits) == 4
    assert economic(ledger, "B", "cash") == 100000



def test_execution_collar_halts_before_out_of_band_fill(e2e):
    _, state, _ = execute(e2e, market(), [order("S", 0, "sell", 1),
        order("C", 1, "sell", 1, 13000), order("B", 2, "buy", 2, 15000)])
    # An aggressive limit is valid; the actual execution price is collar-checked.
    assert [(t.quantity, t.price) for t in state.trades] == [(1, 10000)]
    assert state.statuses[0].phase == "halted"
    assert next(o for o in state.orders if o.account_id == "B").remaining == 1


def test_multiple_assets_share_cash_without_crossing_books(e2e):
    cfg = market()
    cfg["scenario_params"]["instruments"].append({"symbol": "BETA", "issued_shares": 4})
    cfg["scenario_params"]["accounts"][0]["positions"]["BETA"] = 4
    actions = [order("S", 0, "sell", 2),
        action("S", 1, symbol="BETA", side="sell", quantity=2, price=10500),
        order("B", 2, "buy", 2),
        action("B", 3, symbol="BETA", side="buy", quantity=2, price=10500)]
    _, state, ledger = execute(e2e, cfg, actions)
    assert [(t.symbol, t.quantity, t.price) for t in state.trades] == [("ACME", 2, 10000), ("BETA", 2, 10500)]
    assert economic(ledger, "B", "cash") == 59000
    assert economic(ledger, "B", "shares:ACME") == economic(ledger, "B", "shares:BETA") == 2



def test_failed_market_retains_partial_artifacts_and_replays(e2e):
    cfg = market()
    cfg["scenario_params"]["fundamental_shocks"] = [
        {"symbol": "ACME", "time_us": 15, "delta_minor": -20000}]
    run = e2e.run(cfg, expected=1)
    assert run.manifest["status"] == "failed"
    assert "nonpositive fundamental" in run.manifest["result"]["fields"]["error"]
    assert all(c.command.due_time_us < 15 for c in run.commits)
    assert run.csv("trades.csv") == []
    assert economic(run.ledger(), "B", "cash") == 100000
    assert read_json(run.path / "market_metrics.json")["assets"]["ACME"]["trade_count"] == 0
