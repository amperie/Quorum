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
from quorum.packs.market import book, broker, types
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
    return MarketSetup(
        instruments=tuple(Instrument(symbol=i.symbol, currency=i.currency, tick_size=i.tick_size_minor,
            lot_size=i.lot_size, reference_price=i.reference_price_minor, issued_shares=i.issued_shares)
            for i in config.instruments),
        accounts=tuple(Account(account_id=a.account_id, cash=a.settled_cash,
            positions=tuple(Position(symbol=i.symbol, quantity=a.positions.get(i.symbol, 0))
                            for i in config.instruments)) for a in config.accounts),
        sample_interval_us=interval_us,
        max_order_quantity=config.broker.max_order_quantity,
        max_open_orders=config.broker.max_open_orders,
        protection_bps=config.exchange.protection_bps,
    )


class MarketScenario:
    def initialize(self, config: Record, context: InitialContext) -> Record:
        self.context = context
        params = cast(MarketSetup, config)
        return MarketState(setup=params, accounts=params.accounts)

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        current = cast(MarketState, state)
        interval = current.setup.sample_interval_us
        return tuple(ScheduledRequest(due_time_us=t, phase=Phase.METRICS, kind="market.sample",
                     payload=Sample(index=i))
                     for i, t in enumerate(range(self.context.start_time_us + interval - 1,
                                                 self.context.end_time_us, interval)))

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        current = cast(MarketState, state)
        account = next(a for a in current.accounts if a.account_id == actor_id)
        return AgentView(actor_id=actor_id, as_of_time_us=as_of,
                         private_data=(account,) + tuple(o for o in current.orders if o.account_id == actor_id))

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        if command.kind == "market.sample":
            return ValidationResult(accepted=command.actor_id is None, reason_code="system_only")
        if command.kind not in {"market.submit", "market.cancel", "market.replace"}:
            return ValidationResult(accepted=False, reason_code="unsupported_action")
        try:
            broker.apply(cast(MarketState, state), command)
        except ValueError as error:
            return ValidationResult(accepted=False, reason_code=str(error))
        return ValidationResult(accepted=True)

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        current = cast(MarketState, state)
        if command.kind != "market.sample":
            updated, outcome = broker.apply(current, command)
            if command.kind in {"market.submit", "market.replace"}:
                updated, reason = book.match(updated, outcome.order.order_id, command.due_time_us, command.command_id)
                final_order = next(o for o in updated.orders if o.order_id == outcome.order.order_id)
                outcome = types.OrderOutcome(order=final_order, reason=outcome.reason if reason == "open" else reason)
            trades = updated.trades[len(current.trades):]
            return TransitionResult(next_state=updated,
                events=(DomainEvent(kind="market.order", payload=outcome),) +
                       tuple(DomainEvent(kind="market.trade", payload=t) for t in trades))
        samples = tuple(PriceSample(time_us=command.due_time_us, symbol=i.symbol, price=book.reference(current, i.symbol),
                            volume=sum(t.quantity for t in current.trades if t.symbol == i.symbol
                                and command.due_time_us - current.setup.sample_interval_us < t.time_us <= command.due_time_us))
                        for i in current.setup.instruments)
        return TransitionResult(next_state=replace(current, samples=current.samples + samples),
                                events=tuple(DomainEvent(kind="market.sampled", payload=s) for s in samples))

    def assert_invariants(self, state: Record) -> None:
        current = cast(MarketState, state)
        if sum(a.cash for a in current.accounts) != sum(a.cash for a in current.setup.accounts):
            raise ValueError("cash conservation violated")
        if tuple(a.account_id for a in current.accounts) != tuple(a.account_id for a in current.setup.accounts):
            raise ValueError("account topology changed")
        for account in current.accounts:
            if tuple(p.symbol for p in account.positions) != tuple(i.symbol for i in current.setup.instruments):
                raise ValueError("position topology changed")
            if account.cash < 0 or account.reserved_cash < 0 or account.reserved_cash > account.cash:
                raise ValueError("invalid account cash")
            if any(p.quantity < 0 or p.reserved < 0 or p.reserved > p.quantity for p in account.positions):
                raise ValueError("invalid account positions")
        for instrument in current.setup.instruments:
            if sum(p.quantity for a in current.accounts for p in a.positions
                   if p.symbol == instrument.symbol) != instrument.issued_shares:
                raise ValueError("share conservation violated")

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
