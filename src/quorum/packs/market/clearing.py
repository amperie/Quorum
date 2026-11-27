"""Execution obligations and exact-once conservative cash settlement."""
from dataclasses import replace

from quorum.packs.market.broker import reserve
from quorum.packs.market.types import MarketState, Obligation, Order, Trade


def fee(notional: int, bps: int) -> int:
    return (notional * bps + 9999) // 10000


def due_time(state: MarketState, time: int) -> int:
    lag = state.setup.clearing.settlement_lag_sessions
    if lag == 0:
        return time
    calendar = state.setup.calendar
    period = calendar.session_length_us + calendar.closed_us
    day = (time - state.setup.start_time_us) // period
    for _ in range(lag):
        day += 1
        while day in calendar.nontrading_days:
            day += 1
    return state.setup.start_time_us + day * period


def execute(state: MarketState, incoming: Order, resting: Order, quantity: int,
            time: int, trade_id: str, price: int, auction: bool) -> MarketState:
    buyer, seller = (incoming, resting) if incoming.side == "buy" else (resting, incoming)
    rates = state.setup.clearing
    buy_rate = rates.auction_fee_bps if auction else rates.taker_fee_bps if buyer == incoming else rates.maker_fee_bps
    sell_rate = rates.auction_fee_bps if auction else rates.taker_fee_bps if seller == incoming else rates.maker_fee_bps
    notional = quantity * price
    bf, sf = fee(notional, buy_rate), fee(notional, sell_rate)
    obligation = Obligation(obligation_id=trade_id, buyer=buyer.account_id, seller=seller.account_id,
        symbol=incoming.symbol, quantity=quantity, price=price, buyer_fee=bf, seller_fee=sf,
        due_time_us=due_time(state, time), fee_version=rates.fee_version, notional=notional)
    orders = tuple(replace(o, remaining=o.remaining - quantity, filled_quantity=o.filled_quantity + quantity,
        borrowed_remaining=max(0, o.borrowed_remaining - max(0, quantity - (o.remaining-o.borrowed_remaining))),
        status="filled" if o.remaining == quantity else "open")
        if o.order_id in {incoming.order_id, resting.order_id} else o for o in state.orders)
    accounts = []
    for a in state.accounts:
        if a.account_id == buyer.account_id:
            a = replace(a, cash_payable=a.cash_payable + notional + bf,
                positions=tuple(replace(p, receivable=p.receivable + quantity)
                                if p.symbol == incoming.symbol else p for p in a.positions))
        elif a.account_id == seller.account_id:
            a = replace(a, cash_receivable=a.cash_receivable + notional - sf,
                positions=tuple(replace(p, payable=p.payable + quantity)
                                if p.symbol == incoming.symbol else p for p in a.positions))
        elif a.account_id == "__fees":
            a = replace(a, cash_receivable=a.cash_receivable + bf + sf)
        accounts.append(a)
    trade = Trade(trade_id=trade_id, symbol=incoming.symbol, quantity=quantity, price=price,
        buyer=buyer.account_id, seller=seller.account_id, buy_order_id=buyer.order_id,
        sell_order_id=seller.order_id, time_us=time, buyer_fee=bf, seller_fee=sf, fee_version=rates.fee_version,
        maker_order_id=None if auction else resting.order_id, taker_order_id=None if auction else incoming.order_id,
        auction_id=trade_id.rsplit(":auction:", 1)[0] if auction else None,
        settlement_time_us=obligation.due_time_us,
        ticker=next(i.ticker or i.symbol for i in state.instruments if i.symbol == incoming.symbol),
        unit_factor=next(i.unit_factor for i in state.instruments if i.symbol == incoming.symbol))
    pending = replace(state, trades=state.trades + (trade,), obligations=state.obligations + (obligation,),
                      statuses=tuple(replace(s, last_price=price) if s.symbol == incoming.symbol else s for s in state.statuses))
    return reserve(pending, orders, trade_id, tuple(accounts), allow_default=True)


def settle(state: MarketState, obligation_id: str, time: int, command_id: str) -> tuple[MarketState, Obligation]:
    obligation = next(o for o in state.obligations if o.obligation_id == obligation_id)
    if obligation.status == "settled":
        return state, obligation
    if time < obligation.due_time_us:
        raise ValueError("settlement_not_due")
    notional = obligation.notional
    debit, credit = notional + obligation.buyer_fee, notional - obligation.seller_fee
    accounts = []
    for a in state.accounts:
        if a.account_id == obligation.buyer:
            a = replace(a, cash=a.cash - debit, cash_payable=a.cash_payable - debit,
                positions=tuple(replace(p, quantity=p.quantity + obligation.deliver_quantity,
                    receivable=p.receivable - obligation.deliver_quantity) if p.symbol == obligation.symbol else p
                    for p in a.positions))
        elif a.account_id == obligation.seller:
            a = replace(a, cash=a.cash + credit, cash_receivable=a.cash_receivable - credit,
                positions=tuple(replace(p, quantity=p.quantity - obligation.deliver_quantity,
                    payable=p.payable - obligation.deliver_quantity) if p.symbol == obligation.symbol else p
                    for p in a.positions))
        elif a.account_id == "__fees":
            total_fee = obligation.buyer_fee + obligation.seller_fee
            a = replace(a, cash=a.cash + total_fee, cash_receivable=a.cash_receivable - total_fee)
        accounts.append(a)
    settled = replace(obligation, status="settled")
    pending = replace(state, obligations=tuple(settled if o.obligation_id == obligation_id else o for o in state.obligations))
    return reserve(pending, state.orders, command_id, tuple(accounts), allow_default=True), settled


def assert_obligations(state: MarketState) -> None:
    if len({o.obligation_id for o in state.obligations}) != len(state.obligations):
        raise ValueError("duplicate settlement obligation")
    if len(state.obligations) != len(state.trades):
        raise ValueError("trade/obligation count differs")
    for o, t in zip(state.obligations, state.trades):
        if (o.obligation_id, o.buyer, o.seller, o.symbol, o.quantity, o.price, o.buyer_fee, o.seller_fee, o.fee_version) != (
                t.trade_id, t.buyer, t.seller, t.symbol, t.quantity * o.split_factor, t.price, t.buyer_fee, t.seller_fee, t.fee_version):
            raise ValueError("trade/obligation mismatch")
        if o.notional != t.quantity * t.price or o.share_status not in {"active", "redeemed"} or o.split_factor < 1:
            raise ValueError("invalid obligation transformation")
        if o.quantity <= 0 or o.price <= 0 or min(o.buyer_fee, o.seller_fee) < 0 or o.due_time_us != due_time(state, t.time_us) or o.due_time_us != t.settlement_time_us:
            raise ValueError("invalid obligation economics or due date")
        if o.status not in {"pending", "settled"}:
            raise ValueError("invalid obligation status")
    pending = [o for o in state.obligations if o.status == "pending"]
    pending_claims = [c for c in state.cash_claims if c.status == "pending"]
    account_ids = {a.account_id for a in state.accounts}
    if len({c.claim_id for c in state.cash_claims}) != len(state.cash_claims):
        raise ValueError("duplicate cash claim")
    if any(c.amount < 0 or c.status not in {"pending", "paid", "defaulted"} or c.payer not in account_ids or c.payee not in account_ids for c in state.cash_claims):
        raise ValueError("invalid cash claim")
    for a in state.accounts:
        payable = sum(o.notional + o.buyer_fee for o in pending if o.buyer == a.account_id)
        receivable = sum(o.notional - o.seller_fee for o in pending if o.seller == a.account_id)
        if a.account_id == "__fees":
            receivable = sum(o.buyer_fee + o.seller_fee for o in pending)
        payable += sum(c.amount for c in pending_claims if c.payer == a.account_id)
        receivable += sum(c.amount for c in pending_claims if c.payee == a.account_id)
        if a.cash_payable != payable or a.cash_receivable != receivable:
            raise ValueError("cash obligations do not reconcile")
        for p in a.positions:
            if p.receivable != sum(o.deliver_quantity for o in pending if o.buyer == a.account_id and o.symbol == p.symbol) or p.payable != sum(o.deliver_quantity for o in pending if o.seller == a.account_id and o.symbol == p.symbol):
                raise ValueError("share obligations do not reconcile")
