"""Market pack adapter; execution remains owned by the generic engine."""
from dataclasses import replace
from typing import cast

from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Phase,
    Record,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.registry import Registry
from quorum.packs.market import (
    advanced,
    book,
    broker,
    clearing,
    corporate,
    margin,
    risk,
    sessions,
    types,
)
from quorum.packs.market.accounting import assert_journal
from quorum.packs.market.config import MarketConfig
from quorum.packs.market.types import (
    Account,
    Instrument,
    MarketMetrics,
    MarketSetup,
    MarketState,
    Position,
    PriceSample,
    Sample,
)


def setup(config: MarketConfig, interval_us: int) -> MarketSetup:
    corporate_types: dict[str, type[Record]] = {"dividend_record": types.DividendRecord,
        "split": types.Split, "delist": types.Delist, "symbol_change": types.SymbolChange, "status": types.StatusChange}
    corporate_actions = []
    for action in config.corporate_actions:
        excluded = {"kind", "time_us"} | ({"action_id"} if action.kind == "status" else set())
        payload = corporate_types[action.kind](**action.model_dump(exclude=excluded))
        corporate_actions.append(types.CorporateSchedule(time_us=action.time_us,
            kind="market." + action.kind, payload=payload))
    return MarketSetup(
        instruments=tuple(Instrument(symbol=i.symbol, currency=i.currency, tick_size=i.tick_size_minor,
            lot_size=i.lot_size, reference_price=i.reference_price_minor, issued_shares=i.issued_shares, ticker=i.symbol)
            for i in config.instruments),
        accounts=tuple(Account(account_id=a.account_id, cash=a.settled_cash,
            margin_enabled=a.margin_enabled, lending_enabled=a.lending_enabled,
            positions=tuple(Position(symbol=i.symbol, quantity=a.positions.get(i.symbol, 0))
                            for i in config.instruments)) for a in config.accounts) +
                 ((Account(account_id="__fees", cash=0, positions=tuple(Position(symbol=i.symbol, quantity=0)
                    for i in config.instruments)),) if any((config.clearing.maker_fee_bps,
                    config.clearing.taker_fee_bps, config.clearing.auction_fee_bps)) else ()) ,
        sample_interval_us=interval_us,
        max_order_quantity=config.broker.max_order_quantity,
        max_open_orders=config.broker.max_open_orders,
        protection_bps=config.exchange.protection_bps,
        hard_collar_bps=config.exchange.hard_collar_bps,
        gateway_latency_us=config.broker.gateway_latency_us,
        calendar=types.Calendar(**{**config.calendar.model_dump(), "nontrading_days": tuple(config.calendar.nontrading_days)}),
        clearing=types.Clearing(**config.clearing.model_dump()),
        corporate_actions=tuple(corporate_actions),
        margin=types.Margin(enabled=config.broker.margin_enabled, short_selling=config.broker.short_selling,
            cash_lender_id=config.broker.cash_lender_id, interest_annual_bps=config.broker.interest_annual_bps,
            borrow_fee_annual_bps=config.broker.borrow_fee_annual_bps, recall_grace_us=config.broker.recall_grace_us),
    )


class MarketScenario:
    def initialize(self, config: Record, context: InitialContext) -> Record:
        self.context = context
        params = replace(cast(MarketSetup, config), start_time_us=context.start_time_us)
        return MarketState(setup=params, instruments=params.instruments, accounts=params.accounts,
                           statuses=tuple(types.MarketStatus(symbol=i.symbol, reference_price=i.reference_price, last_price=i.reference_price,
                               phase="continuous" if params.calendar.mode == "continuous" else "closed" if 0 in params.calendar.nontrading_days else "pre_open")
                               for i in params.instruments))

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        current = cast(MarketState, state)
        interval = current.setup.sample_interval_us
        return tuple(ScheduledRequest(due_time_us=t, phase=Phase.METRICS, kind="market.sample",
                     payload=Sample(index=i))
                     for i, t in enumerate(range(self.context.start_time_us + interval - 1,
                                                 self.context.end_time_us, interval))) + sessions.schedule(current, self.context.start_time_us, self.context.end_time_us) + tuple(
            ScheduledRequest(due_time_us=a.time_us, phase=Phase.SESSION if a.kind == "market.status" else Phase.CONTROL,
                             kind=a.kind, payload=a.payload)
            for a in current.setup.corporate_actions) + risk.schedule(current, self.context.start_time_us, self.context.end_time_us)

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        current = cast(MarketState, state)
        account = next(a for a in current.accounts if a.account_id == actor_id)
        return AgentView(actor_id=actor_id, as_of_time_us=as_of,
                         private_data=(account,) + tuple(o for o in current.orders if o.account_id == actor_id) +
                         tuple(loan for loan in current.stock_loans if actor_id in {loan.lender, loan.borrower}) +
                         tuple(loan for loan in current.cash_loans if actor_id in {loan.lender, loan.borrower}))

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        if command.kind == "market.recall":
            request_recall = cast(types.Recall, command.payload)
            loan = next((v for v in cast(MarketState, state).stock_loans if v.loan_id == request_recall.loan_id), None)
            return ValidationResult(accepted=loan is not None and command.actor_id in {None, loan.lender}, reason_code="invalid_recall")
        if command.kind in {"market.risk", "market.risk_complete", "market.liquidate", "market.accrue"}:
            valid = cast(MarketState, state).setup.margin.enabled and command.actor_id is None
            if isinstance(command.payload, types.Accrue):
                calendar = cast(MarketState, state).setup.calendar
                valid = valid and command.payload.day > 0 and command.payload.day not in calendar.nontrading_days and command.due_time_us == cast(MarketState, state).setup.start_time_us + command.payload.day * (calendar.session_length_us + calendar.closed_us)
            if isinstance(command.payload, (types.RiskCheck, types.Liquidate)):
                valid = valid and any(a.account_id == command.payload.account_id and a.margin_enabled for a in cast(MarketState, state).accounts)
            return ValidationResult(accepted=valid, reason_code="invalid_risk_command")
        if command.kind == "market.sample":
            return ValidationResult(accepted=command.actor_id is None, reason_code="system_only")
        if command.kind == "market.status":
            request = cast(types.StatusChange, command.payload)
            return ValidationResult(accepted=command.actor_id is None and request.symbol in
                {i.symbol for i in cast(MarketState, state).instruments} and request.phase in
                {"pre_open", "opening_auction", "continuous", "closing_auction", "closed", "halted", "reopen"}
                and sessions.valid_change(cast(MarketState, state), request),
                reason_code="invalid_system_status")
        if command.kind in {"market.dividend_record", "market.split", "market.delist", "market.symbol_change"}:
            payload = cast(types.DividendRecord | types.Split | types.Delist | types.SymbolChange, command.payload)
            return ValidationResult(accepted=command.actor_id is None and command.phase == Phase.CONTROL and payload.symbol in
                {i.symbol for i in cast(MarketState, state).instruments} and
                (not isinstance(payload, (types.DividendRecord, types.Delist)) or payload.issuer_id in
                    {a.account_id for a in cast(MarketState, state).accounts}), reason_code="invalid_corporate_action")
        if command.kind == "market.pay_claim":
            request_pay = cast(types.PayClaim, command.payload)
            return ValidationResult(accepted=command.actor_id is None and any(
                c.claim_id == request_pay.claim_id for c in cast(MarketState, state).cash_claims),
                reason_code="invalid_claim_payment")
        if command.kind == "market.settle":
            request_settle = cast(types.Settle, command.payload)
            return ValidationResult(accepted=command.actor_id is None and any(
                o.obligation_id == request_settle.obligation_id for o in cast(MarketState, state).obligations),
                reason_code="invalid_settlement")
        if command.kind == "market.activate":
            request_activation = cast(types.Activate, command.payload)
            return ValidationResult(accepted=command.actor_id is None and any(
                o.order_id == request_activation.order_id for o in cast(MarketState, state).orders),
                reason_code="invalid_activation")
        if command.kind not in {"market.submit", "market.cancel", "market.replace"}:
            return ValidationResult(accepted=False, reason_code="unsupported_action")
        try:
            broker.apply(cast(MarketState, state), command)
        except ValueError as error:
            return ValidationResult(accepted=False, reason_code=str(error))
        return ValidationResult(accepted=True)

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        current = cast(MarketState, state)
        events: list[DomainEvent] = []
        extra_requests: tuple[ScheduledRequest, ...] = ()
        if command.kind == "market.sample":
            sampled = self.sample(current, command)
            updated = cast(MarketState, sampled.next_state)
            events.extend(sampled.events)
        elif command.kind in {"market.risk", "market.risk_complete"}:
            updated, extra_requests, outcome_risk = risk.check(current, cast(types.RiskCheck, command.payload).account_id,
                                                             command.due_time_us, command.command_id)
            events.append(DomainEvent(kind="market.risk_outcome", payload=outcome_risk))
        elif command.kind == "market.liquidate":
            updated, liquidation_events = risk.liquidate(current, cast(types.Liquidate, command.payload), command)
            events.extend(liquidation_events)
        elif command.kind == "market.recall":
            updated, extra_requests = risk.recall(current, cast(types.Recall, command.payload), command.due_time_us, command.command_id)
            if updated is not current:
                events.append(DomainEvent(kind="market.recalled", payload=command.payload))
        elif command.kind == "market.accrue":
            day = cast(types.Accrue, command.payload).day
            updated, interest, fees = margin.accrue(current, day, command.command_id)
            if updated is not current:
                events.append(DomainEvent(kind="market.accrued", payload=types.AccrualOutcome(day=day, interest=interest, borrow_fees=fees)))
        elif command.kind in {"market.dividend_record", "market.split", "market.delist", "market.symbol_change", "market.pay_claim"}:
            try:
                if command.kind == "market.pay_claim":
                    updated, paid = corporate.pay(current, cast(types.PayClaim, command.payload),
                                                   command.due_time_us, command.command_id)
                    if updated is not current:
                        events.append(DomainEvent(kind="market.claim_paid", payload=paid))
                else:
                    updated, outcome_corporate = corporate.apply(current, command.payload, command.due_time_us)
                    events.append(DomainEvent(kind="market.corporate", payload=outcome_corporate))
            except ValueError as error:
                reason = "corporate_action_failed: " + str(error)
                return TransitionResult(next_state=current, failure_reason=reason,
                    events=(DomainEvent(kind="market.corporate_failed", payload=types.SettlementFailure(
                        obligation_id=command.command_id, reason=reason)),))
        elif command.kind == "market.settle":
            obligation_id = cast(types.Settle, command.payload).obligation_id
            try:
                updated, settled = clearing.settle(current, obligation_id, command.due_time_us, command.command_id)
            except ValueError as error:
                reason = "settlement_failed: " + str(error)
                return TransitionResult(next_state=current, failure_reason=reason,
                    events=(DomainEvent(kind="market.settlement_failed",
                        payload=types.SettlementFailure(obligation_id=obligation_id, reason=reason)),))
            if updated is not current:
                events.append(DomainEvent(kind="market.settled", payload=settled))
        elif command.kind == "market.status":
            request = cast(types.StatusChange, command.payload)
            updated, removed = sessions.change(current, request, command.due_time_us, command.command_id)
            old_phase = next(s.phase for s in current.statuses if s.symbol == request.symbol)
            if request.phase == "reopen" or (request.phase == "continuous" and old_phase in {"pre_open", "opening_auction"}) or (request.phase == "closed" and old_phase == "closing_auction"):
                trades = updated.trades[len(current.trades):]
                events.append(DomainEvent(kind="market.auction", payload=types.AuctionOutcome(
                    symbol=request.symbol, price=trades[0].price if trades else None,
                    volume=sum(t.quantity for t in trades), self_cross_cancellations=removed)))
        elif command.kind == "market.activate":
            updated, outcome = advanced.activate(current, cast(types.Activate, command.payload).order_id,
                                                command.due_time_us, command.command_id, command.sequence)
            events.append(DomainEvent(kind="market.order", payload=outcome))
        else:
            updated, outcome = broker.apply(current, command)
            if command.kind in {"market.submit", "market.replace"}:
                updated, reason = book.match(updated, outcome.order.order_id, command.due_time_us, command.command_id)
                final_order = next(o for o in updated.orders if o.order_id == outcome.order.order_id)
                outcome = types.OrderOutcome(order=final_order, reason=outcome.reason if reason == "open" else reason)
            events.append(DomainEvent(kind="market.order", payload=outcome))
        trades = updated.trades[len(current.trades):]
        events.extend(DomainEvent(kind="market.trade", payload=t) for t in trades)
        events.extend(DomainEvent(kind="market.status_changed", payload=s)
                      for s in updated.statuses if s not in current.statuses)
        updated, pending = advanced.trigger(updated, trades, command.due_time_us)
        events.extend(DomainEvent(kind="market.stop_triggered", payload=p.payload) for p in pending)
        obligations = updated.obligations[len(current.obligations):]
        events.extend(DomainEvent(kind="market.cleared", payload=o) for o in obligations)
        settlement_requests = tuple(ScheduledRequest(due_time_us=o.due_time_us,
            phase=Phase.ACTION if o.due_time_us == command.due_time_us else Phase.CONTROL,
            kind="market.settle", payload=types.Settle(obligation_id=o.obligation_id)) for o in obligations)
        new_claims = updated.cash_claims[len(current.cash_claims):]
        events.extend(DomainEvent(kind="market.claim_defaulted" if c.status == "defaulted" else "market.claim_created", payload=c)
                      for c in new_claims)
        claim_requests = tuple(ScheduledRequest(due_time_us=c.due_time_us, phase=Phase.CONTROL,
            kind="market.pay_claim", payload=types.PayClaim(claim_id=c.claim_id)) for c in new_claims if c.status == "pending")
        if updated.setup.margin.enabled and command.kind not in {"market.risk", "market.risk_complete", "market.liquidate", "market.recall"}:
            due = command.due_time_us + (1 if command.phase > Phase.ACTION else 0)
            extra_requests += tuple(ScheduledRequest(due_time_us=due, phase=Phase.ACTION, kind="market.risk",
                payload=types.RiskCheck(account_id=a.account_id)) for a in updated.accounts if a.margin_enabled)
        return TransitionResult(next_state=updated, events=tuple(events),
                                scheduled_requests=pending + settlement_requests + claim_requests + extra_requests)

    def sample(self, current: MarketState, command: CommandEnvelope) -> TransitionResult:
        samples = tuple(PriceSample(time_us=command.due_time_us, symbol=i.symbol, price=book.reference(current, i.symbol),
                            volume=sum(t.quantity for t in current.trades if t.symbol == i.symbol
                                and command.due_time_us - current.setup.sample_interval_us < t.time_us <= command.due_time_us))
                        for i in current.instruments)
        return TransitionResult(next_state=replace(current, samples=current.samples + samples),
                                events=tuple(DomainEvent(kind="market.sampled", payload=s) for s in samples))

    def assert_invariants(self, state: Record) -> None:
        current = cast(MarketState, state)
        if tuple(i.symbol for i in current.instruments) != tuple(i.symbol for i in current.setup.instruments):
            raise ValueError("asset identity changed")
        if len({i.ticker or i.symbol for i in current.instruments}) != len(current.instruments):
            raise ValueError("duplicate ticker")
        if sum(a.cash for a in current.accounts) != sum(a.cash for a in current.setup.accounts):
            raise ValueError("cash conservation violated")
        if tuple(a.account_id for a in current.accounts) != tuple(a.account_id for a in current.setup.accounts):
            raise ValueError("account topology changed")
        for account, original in zip(current.accounts, current.setup.accounts):
            if (account.margin_enabled, account.lending_enabled) != (original.margin_enabled, original.lending_enabled):
                raise ValueError("account permissions changed")
            if tuple(p.symbol for p in account.positions) != tuple(i.symbol for i in current.instruments):
                raise ValueError("position topology changed")
            if account.cash < 0 or account.reserved_cash < 0 or account.reserved_cash > account.cash:
                raise ValueError("invalid account cash")
            if any(p.quantity < 0 or p.reserved < 0 or p.reserved > p.quantity for p in account.positions):
                raise ValueError("invalid account positions")
        for instrument in current.instruments:
            if sum(p.quantity for a in current.accounts for p in a.positions
                   if p.symbol == instrument.symbol) != instrument.issued_shares:
                raise ValueError("share conservation violated")

        if tuple(s.symbol for s in current.statuses) != tuple(i.symbol for i in current.instruments):
            raise ValueError("invalid market status topology")
        for s, i in zip(current.statuses, current.instruments):
            if s.phase not in {"pre_open", "opening_auction", "continuous", "closing_auction", "closed", "halted", "delisted"} or s.reference_price <= 0 or s.reference_price % i.tick_size or s.last_price <= 0 or s.last_price % i.tick_size:
                raise ValueError("invalid market status")
        margin.assert_loans(current)
        clearing.assert_obligations(current)
        assert_journal(current)
        broker.assert_reservations(current)

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        current = cast(MarketState, state)
        return MarketMetrics(sample_count=len(current.samples), traded_volume=sum(t.quantity for t in current.trades),
                             no_trade_samples=sum(s.volume == 0 for s in current.samples),
                             total_cash=sum(a.cash for a in current.accounts))

    def serialize_state(self, state: Record) -> Record:
        return state


def register(registry: Registry) -> None:
    for cls in vars(types).values():
        if isinstance(cls, type) and issubclass(cls, Record) and cls.__module__ == types.__name__:
            registry.codec.register(cls)
    registry.scenario("market", MarketSetup, MarketScenario)
    registry.action("market.sample", Sample)
    registry.event("market.sampled", PriceSample)
    registry.action("market.submit", types.Submit)
    registry.action("market.cancel", types.Cancel)
    registry.action("market.replace", types.Replace)
    registry.event("market.order", types.OrderOutcome)
    registry.event("market.trade", types.Trade)
    registry.action("market.status", types.StatusChange)
    registry.action("market.activate", types.Activate)
    registry.event("market.status_changed", types.MarketStatus)
    registry.event("market.auction", types.AuctionOutcome)
    registry.event("market.stop_triggered", types.Activate)
    registry.action("market.settle", types.Settle)
    registry.event("market.cleared", types.Obligation)
    registry.event("market.settled", types.Obligation)
    registry.event("market.settlement_failed", types.SettlementFailure)
    registry.action("market.dividend_record", types.DividendRecord)
    registry.action("market.split", types.Split)
    registry.action("market.delist", types.Delist)
    registry.action("market.symbol_change", types.SymbolChange)
    registry.action("market.pay_claim", types.PayClaim)
    registry.event("market.corporate", types.CorporateOutcome)
    registry.event("market.corporate_failed", types.SettlementFailure)
    registry.event("market.claim_created", types.CashClaim)
    registry.event("market.claim_paid", types.CashClaim)
    registry.action("market.recall", types.Recall)
    registry.action("market.accrue", types.Accrue)
    registry.action("market.liquidate", types.Liquidate)
    registry.action("market.risk", types.RiskCheck)
    registry.action("market.risk_complete", types.RiskCheck)
    registry.event("market.recalled", types.Recall)
    registry.event("market.accrued", types.AccrualOutcome)
    registry.event("market.risk_outcome", types.RiskOutcome)
    registry.event("market.claim_defaulted", types.CashClaim)
