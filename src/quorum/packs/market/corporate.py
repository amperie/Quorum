"""Funded distributions, integer splits and instrument termination."""
from dataclasses import replace
from typing import cast

from quorum.core.contracts import Record
from quorum.packs.market import book
from quorum.packs.market.accounting import update_accounts
from quorum.packs.market.broker import max_fee, reserved_accounts
from quorum.packs.market.controls import set_status, status
from quorum.packs.market.types import (
    CashClaim,
    CorporateOutcome,
    Delist,
    DividendRecord,
    Entitlement,
    MarketState,
    PayClaim,
    Split,
    SymbolChange,
)


def claims(state: MarketState, additions: tuple[CashClaim, ...], transaction_id: str) -> MarketState:
    if len({c.claim_id for c in state.cash_claims + additions}) != len(state.cash_claims + additions):
        raise ValueError("duplicate cash claim")
    accounts = tuple(replace(a,
        cash_payable=a.cash_payable + sum(c.amount for c in additions if c.payer == a.account_id),
        cash_receivable=a.cash_receivable + sum(c.amount for c in additions if c.payee == a.account_id))
        for a in state.accounts)
    updated = update_accounts(state, reserved_accounts(accounts, state.orders, max_fee(state)), transaction_id)
    return replace(updated, cash_claims=state.cash_claims + additions)


def pay(state: MarketState, request: PayClaim, time: int, command_id: str) -> tuple[MarketState, CashClaim]:
    claim = next(c for c in state.cash_claims if c.claim_id == request.claim_id)
    if claim.status == "paid":
        return state, claim
    if time < claim.due_time_us:
        raise ValueError("cash claim not due")
    accounts = tuple(replace(a,
        cash=a.cash + (claim.amount if a.account_id == claim.payee else 0) -
                      (claim.amount if a.account_id == claim.payer else 0),
        cash_payable=a.cash_payable - (claim.amount if a.account_id == claim.payer else 0),
        cash_receivable=a.cash_receivable - (claim.amount if a.account_id == claim.payee else 0))
        for a in state.accounts)
    updated = update_accounts(state, reserved_accounts(accounts, state.orders, max_fee(state)), command_id)
    paid = replace(claim, status="paid")
    return replace(updated, cash_claims=tuple(paid if c.claim_id == claim.claim_id else c for c in state.cash_claims)), paid


def cancel_instrument(state: MarketState, symbol: str, action_id: str) -> MarketState:
    for order in tuple(state.orders):
        if order.symbol == symbol and order.status in {"open", "dormant", "pending"}:
            state = book.terminal(state, order.order_id, "cancelled", action_id + ":cancel:" + order.order_id)
    return state


def distribute(state: MarketState, action: DividendRecord | Delist, time: int) -> MarketState:
    price = action.amount_per_share if isinstance(action, DividendRecord) else action.redemption_price
    due = action.pay_time_us if isinstance(action, DividendRecord) else time
    entitlements = tuple(Entitlement(action_id=action.action_id, symbol=action.symbol,
        account_id=a.account_id, quantity=p.economic_quantity, amount=p.economic_quantity * price)
        for a in state.accounts for p in a.positions if p.symbol == action.symbol and p.economic_quantity)
    if any(e.quantity < 0 for e in entitlements):
        raise ValueError("short distributions require the lending milestone")
    additions = tuple(CashClaim(claim_id=action.action_id + ":" + e.account_id, action_id=action.action_id,
        payer=action.issuer_id, payee=e.account_id, amount=e.amount, due_time_us=due)
        for e in entitlements if e.amount and e.account_id != action.issuer_id)
    updated = claims(state, additions, action.action_id + ":claims")
    return replace(updated, entitlements=state.entitlements + entitlements)


def apply(state: MarketState, payload: Record, time: int) -> tuple[MarketState, CorporateOutcome]:
    action = cast(DividendRecord | Split | Delist | SymbolChange, payload)
    kind = type(action).__name__
    if action.action_id in state.applied_actions:
        if action not in state.corporate_history:
            raise ValueError("corporate action ID reused with different payload")
        return state, CorporateOutcome(action_id=action.action_id, symbol=action.symbol,
                                        kind=kind, detail="already_applied")
    instrument = next(i for i in state.instruments if i.symbol == action.symbol)
    if status(state, action.symbol).phase == "delisted":
        raise ValueError("instrument already delisted")
    if isinstance(action, DividendRecord):
        if action.amount_per_share <= 0 or action.pay_time_us < time:
            raise ValueError("invalid dividend")
        updated = distribute(state, action, time)
        detail = "economic ownership recorded; issuer funding reserved"
    elif isinstance(action, Split):
        if action.ratio < 2:
            raise ValueError("only integer forward splits of at least two are supported")
        state = cancel_instrument(state, action.symbol, action.action_id)
        tick, ratio = instrument.tick_size, action.ratio
        def adjusted(price: int) -> int:
            result = price // (ratio * tick) * tick
            if result <= 0:
                raise ValueError("split would produce a nonpositive reference")
            return result
        new_instrument = replace(instrument, issued_shares=instrument.issued_shares * ratio,
                                 reference_price=adjusted(instrument.reference_price))
        instruments = tuple(new_instrument if i.symbol == action.symbol else i for i in state.instruments)
        accounts = tuple(replace(a, positions=tuple(replace(p, quantity=p.quantity * ratio,
            reserved=p.reserved * ratio, receivable=p.receivable * ratio, payable=p.payable * ratio)
            if p.symbol == action.symbol else p for p in a.positions)) for a in state.accounts)
        updated = update_accounts(state, accounts, action.action_id + ":split", instruments)
        updated = replace(updated,
            obligations=tuple(replace(o, quantity=o.quantity * ratio, split_factor=o.split_factor * ratio)
                if o.symbol == action.symbol and o.share_status == "active" else o for o in state.obligations),
            statuses=tuple(replace(s, reference_price=adjusted(s.reference_price), last_price=adjusted(s.last_price))
                if s.symbol == action.symbol else s for s in state.statuses))
        detail = f"ratio={ratio}; reference={instrument.reference_price}->{new_instrument.reference_price}; tick rounding=floor"
    elif isinstance(action, Delist):
        if action.redemption_price < 0:
            raise ValueError("negative redemption")
        state = cancel_instrument(state, action.symbol, action.action_id)
        state = distribute(state, action, time)
        instruments = tuple(replace(i, issued_shares=0) if i.symbol == action.symbol else i for i in state.instruments)
        accounts = tuple(replace(a, positions=tuple(replace(p, quantity=0, reserved=0, receivable=0, payable=0)
            if p.symbol == action.symbol else p for p in a.positions)) for a in state.accounts)
        updated = update_accounts(state, accounts, action.action_id + ":retire", instruments)
        updated = replace(updated, obligations=tuple(replace(o, share_status="redeemed")
                          if o.symbol == action.symbol else o for o in updated.obligations))
        updated = set_status(updated, action.symbol, "delisted")
        detail = "economic owners redeemed; shares retired; trade cash obligations retain due dates"
    else:
        if any((i.ticker or i.symbol) == action.new_symbol for i in state.instruments if i.symbol != action.symbol):
            raise ValueError("ticker already in use")
        updated = replace(state, instruments=tuple(replace(i, ticker=action.new_symbol)
                          if i.symbol == action.symbol else i for i in state.instruments))
        detail = f"ticker={instrument.ticker or instrument.symbol}->{action.new_symbol}; asset identity retained"
    updated = replace(updated, applied_actions=updated.applied_actions | {action.action_id},
                      corporate_history=updated.corporate_history + (action,))
    return updated, CorporateOutcome(action_id=action.action_id, symbol=action.symbol, kind=kind, detail=detail)
