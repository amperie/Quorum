"""Margin calls, recalls and finite protected liquidation attempts."""
from dataclasses import replace

from quorum.core.contracts import CommandEnvelope, DomainEvent, Phase, ScheduledRequest
from quorum.packs.market import book, broker, margin
from quorum.packs.market.types import (
    Accrue,
    Liquidate,
    MarketState,
    Recall,
    RiskCheck,
    RiskOutcome,
    Submit,
)


def schedule(state: MarketState, start: int, end: int) -> tuple[ScheduledRequest, ...]:
    if not state.setup.margin.enabled:
        return ()
    calendar = state.setup.calendar
    period = calendar.session_length_us + calendar.closed_us
    return tuple(ScheduledRequest(due_time_us=start+day*period, phase=Phase.CONTROL,
                 kind="market.accrue", payload=Accrue(day=day))
                 for day in range(1, (end-start+period-1)//period) if day not in calendar.nontrading_days)


def check(state: MarketState, actor: str, time: int, command_id: str) -> tuple[MarketState, tuple[ScheduledRequest, ...], RiskOutcome]:
    state = margin.reserve(state, state.orders, command_id + ":mark", allow_default=True)
    equity, gross = margin.risk(state, actor)
    account = next(a for a in state.accounts if a.account_id == actor)
    breach = equity < 0 or equity*10 < gross*3 or account.collateral_deficit > 0
    pending: tuple[ScheduledRequest, ...] = ()
    if breach and actor not in state.liquidation_accounts:
        state = replace(state, accounts=tuple(replace(a, account_status="default" if equity < 0 else "restricted")
                                              if a.account_id == actor else a for a in state.accounts),
                        liquidation_accounts=state.liquidation_accounts | {actor})
        for order in tuple(state.orders):
            if order.account_id == actor and order.status in margin.ACTIVE:
                state = book.terminal(state, order.order_id, "cancelled", command_id + ":cancel:" + order.order_id)
        state = margin.reserve(state, state.orders, command_id + ":collateral")
        pending = tuple(ScheduledRequest(due_time_us=time, phase=Phase.ACTION, kind="market.liquidate",
            payload=Liquidate(account_id=actor, symbol=p.symbol)) for p in sorted(account.positions, key=lambda p: p.symbol)
            if p.economic_quantity)
        pending += (ScheduledRequest(due_time_us=time, phase=Phase.ACTION, kind="market.risk_complete",
                                    payload=RiskCheck(account_id=actor)),)
    elif actor in state.liquidation_accounts:
        status = "default" if equity < 0 else "restricted"
        current = next(a for a in state.accounts if a.account_id == actor)
        if gross == 0 and current.margin_debt == 0 and equity >= 0:
            status = "active"
            state = replace(state, liquidation_accounts=state.liquidation_accounts - {actor})
        state = replace(state, accounts=tuple(replace(a, account_status=status) if a.account_id == actor else a
                                              for a in state.accounts))
    elif not breach and account.account_status == "restricted" and not any(
            loan.borrower == actor and loan.recalled_at is not None and loan.quantity for loan in state.stock_loans):
        state = replace(state, accounts=tuple(replace(a, account_status="active") if a.account_id == actor else a for a in state.accounts))
    current = next(a for a in state.accounts if a.account_id == actor)
    return state, pending, RiskOutcome(account_id=actor, status=current.account_status,
        equity=equity, gross_exposure=gross, reason="maintenance_breach" if breach else "maintenance_ok")


def liquidate(state: MarketState, request: Liquidate, command: CommandEnvelope) -> tuple[MarketState, tuple[DomainEvent, ...]]:
    # Release unused locates and settle any cover inventory before sizing a buy-in.
    state = margin.reserve(state, state.orders, command.command_id + ":release", allow_default=True)
    account = next(a for a in state.accounts if a.account_id == request.account_id)
    position = next(p for p in account.positions if p.symbol == request.symbol)
    quantity = position.economic_quantity
    if request.loan_id is not None:
        loan = next(loan for loan in state.stock_loans if loan.loan_id == request.loan_id)
        quantity = -min(loan.quantity, max(0, position.borrowed-position.receivable))
    if not quantity:
        return state, ()
    side = "sell" if quantity > 0 else "buy"
    instrument = next(i for i in state.instruments if i.symbol == request.symbol)
    remaining = abs(quantity)
    events = []
    batch = 0
    while remaining:
        size = min(remaining, state.setup.max_order_quantity)
        size = size // instrument.lot_size * instrument.lot_size
        if not size:
            break
        internal = replace(command, command_id=command.command_id + ":order:" + str(batch),
            actor_id=request.account_id, kind="market.submit",
            payload=Submit(symbol=instrument.ticker or instrument.symbol, side=side,
                           price=0, quantity=size, order_type="market", time_in_force="IOC"))
        before = len(state.trades)
        try:
            candidate, outcome = broker.apply(state, internal, liquidation=True)
            candidate, reason = book.match(candidate, outcome.order.order_id, command.due_time_us, internal.command_id)
        except ValueError as error:
            events.append(DomainEvent(kind="market.risk_outcome", payload=RiskOutcome(
                account_id=request.account_id, status="restricted", equity=margin.risk(state, request.account_id)[0],
                gross_exposure=margin.risk(state, request.account_id)[1], reason="liquidation_rejected:" + str(error))))
            break
        state = candidate
        filled = sum(t.quantity for t in state.trades[before:])
        events.append(DomainEvent(kind="market.order", payload=replace(outcome,
            order=next(o for o in state.orders if o.order_id == outcome.order.order_id), reason=reason)))
        remaining -= filled
        batch += 1
        if filled < size:
            break
    equity, gross = margin.risk(state, request.account_id)
    status = "default" if equity < 0 else "restricted"
    state = replace(state, accounts=tuple(replace(a, account_status=status)
                                          if a.account_id == request.account_id else a for a in state.accounts))
    events.append(DomainEvent(kind="market.risk_outcome", payload=RiskOutcome(
        account_id=request.account_id, status=status, equity=equity, gross_exposure=gross,
        reason="liquidation_unfilled" if remaining else "liquidation_executed")))
    return state, tuple(events)


def recall(state: MarketState, request: Recall, time: int, command_id: str) -> tuple[MarketState, tuple[ScheduledRequest, ...]]:
    loan = next(loan for loan in state.stock_loans if loan.loan_id == request.loan_id)
    if loan.recalled_at is not None or loan.quantity == 0:
        return state, ()
    state = replace(state, stock_loans=tuple(replace(v, recalled_at=time) if v.loan_id == loan.loan_id else v
                                            for v in state.stock_loans))
    order = next(o for o in state.orders if o.order_id == loan.order_id)
    if order.status in margin.ACTIVE:
        state = book.terminal(state, order.order_id, "cancelled", command_id + ":cancel")
    due = time + state.setup.margin.recall_grace_us
    return state, (ScheduledRequest(due_time_us=due, phase=Phase.ACTION, kind="market.liquidate",
        payload=Liquidate(account_id=loan.borrower, symbol=loan.symbol, loan_id=loan.loan_id)),)
