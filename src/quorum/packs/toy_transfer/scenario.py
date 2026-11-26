"""Small resource-transfer pack used to validate the framework."""
from dataclasses import dataclass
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
from quorum.core.delivery import DeliveryEnvelope
from quorum.core.observers import HoldRequest, Observation
from quorum.core.registry import Registry


@dataclass(frozen=True, kw_only=True)
class ToyConfig(Record):
    initial_a: int = 5
    initial_b: int = 0
    hold_scheduled: bool = False


@dataclass(frozen=True, kw_only=True)
class ToyState(Record):
    a: int
    b: int
    supply: int


@dataclass(frozen=True, kw_only=True)
class Transfer(Record):
    quantity: int
    recipient: str


@dataclass(frozen=True, kw_only=True)
class TransferReceipt(Record):
    sender: str
    recipient: str
    quantity: int


@dataclass(frozen=True, kw_only=True)
class Balance(Record):
    units: int


@dataclass(frozen=True, kw_only=True)
class Notice(Record):
    message_id: str
    text: str
    available_at: int


@dataclass(frozen=True, kw_only=True)
class PublicNotice(Record):
    message_id: str
    text: str


@dataclass(frozen=True, kw_only=True)
class ToyDecision(Record):
    quantity: int
    recipient: str


@dataclass(frozen=True, kw_only=True)
class ToyMetrics(Record):
    balance_a: int
    balance_b: int
    successful_transfers: int
    rejected_transfers: int
    delivered_messages: int
    held_messages: int


class ToyScenario:
    def initialize(self, config: Record, context: InitialContext) -> Record:
        cfg = cast(ToyConfig, config)
        if cfg.initial_a < 0 or cfg.initial_b < 0:
            raise ValueError("negative initial resource")
        self.start = context.start_time_us
        return ToyState(a=cfg.initial_a, b=cfg.initial_b, supply=cfg.initial_a + cfg.initial_b)

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        return (
            ScheduledRequest(due_time_us=self.start, phase=Phase.CONTROL, kind="toy.notice",
                payload=Notice(message_id="welcome", text="Welcome", available_at=self.start)),
            ScheduledRequest(due_time_us=self.start + 10, phase=Phase.ACTION, kind="toy.notice",
                payload=Notice(message_id="scheduled", text="Scheduled public notice",
                               available_at=self.start + 20)),
        )

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        current = cast(ToyState, state)
        if actor_id not in {"A", "B"}:
            raise ValueError("unknown toy actor")
        return AgentView(actor_id=actor_id, as_of_time_us=as_of,
                         private_data=(Balance(units=current.a if actor_id == "A" else current.b),))

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        if command.kind == "toy.notice":
            return ValidationResult(accepted=command.actor_id is None, reason_code="system_only")
        transfer = cast(Transfer, command.payload)
        current = cast(ToyState, state)
        if command.actor_id not in {"A", "B"} or transfer.recipient not in {"A", "B"}:
            return ValidationResult(accepted=False, reason_code="unknown_actor")
        if transfer.recipient == command.actor_id or transfer.quantity <= 0:
            return ValidationResult(accepted=False, reason_code="invalid_transfer")
        balance = current.a if command.actor_id == "A" else current.b
        return ValidationResult(accepted=balance >= transfer.quantity,
                                reason_code=None if balance >= transfer.quantity else "insufficient")

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        current = cast(ToyState, state)
        if command.kind == "toy.notice":
            notice = cast(Notice, command.payload)
            return TransitionResult(next_state=state, events=(DomainEvent(
                kind="core.publish", payload=DeliveryEnvelope(
                    message_id=notice.message_id, sender_id="system", recipient_ids=("A", "B"),
                    channel="public", available_at=notice.available_at,
                    payload=PublicNotice(message_id=notice.message_id, text=notice.text))),))
        transfer = cast(Transfer, command.payload)
        direction = -1 if command.actor_id == "A" else 1
        next_state = ToyState(a=current.a + direction * transfer.quantity,
                              b=current.b - direction * transfer.quantity, supply=current.supply)
        receipt = TransferReceipt(sender=cast(str, command.actor_id),
                                  recipient=transfer.recipient, quantity=transfer.quantity)
        return TransitionResult(next_state=next_state, events=(
            DomainEvent(kind="toy.transferred", payload=receipt),
            DomainEvent(kind="core.publish", payload=DeliveryEnvelope(
                message_id=f"ack:{command.command_id}", sender_id="system",
                recipient_ids=(cast(str, command.actor_id),), channel="private",
                available_at=command.due_time_us + 1, payload=receipt)),
        ))

    def assert_invariants(self, state: Record) -> None:
        current = cast(ToyState, state)
        if current.a < 0 or current.b < 0 or current.a + current.b != current.supply:
            raise ValueError("resource conservation violated")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        current = cast(ToyState, state)
        return ToyMetrics(
            balance_a=current.a, balance_b=current.b,
            successful_transfers=sum(e.kind == "toy.transferred" for e in events),
            rejected_transfers=sum(e.kind == "rejected" and
                                   getattr(e.payload, "reason_code", None) == "insufficient" for e in events),
            delivered_messages=sum(e.kind == "core.delivered" for e in events),
            held_messages=sum(e.kind == "core.held" and getattr(e.payload, "applied", False) for e in events),
        )

    def serialize_state(self, state: Record) -> Record:
        return state


class HoldScheduled:
    def observe(self, observation: Observation) -> tuple[HoldRequest, ...]:
        return tuple(HoldRequest(message_id=item.message_id) for item in observation.items
                     if isinstance(item, PublicNotice) and item.message_id == "scheduled")


def project_public(event: EventEnvelope) -> Record | None:
    message = cast(DeliveryEnvelope, event.payload)
    return message.payload if message.channel == "public" and isinstance(message.payload, PublicNotice) else None


def register(registry: Registry) -> None:
    for cls in (ToyConfig, ToyState, Transfer, TransferReceipt, Balance, Notice, PublicNotice,
                ToyDecision, ToyMetrics):
        registry.codec.register(cls)
    registry.scenario("toy_transfer", ToyConfig, ToyScenario)
    registry.action("toy.transfer", Transfer)
    registry.action("toy.notice", Notice)
    registry.event("toy.transferred", TransferReceipt)
