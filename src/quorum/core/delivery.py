"""Pure delivery-state transitions and actor-scoped projections."""
from dataclasses import dataclass, replace
from typing import Literal

from quorum.core.contracts import AgentView, Record


@dataclass(frozen=True, kw_only=True)
class DeliveryEnvelope(Record):
    message_id: str
    sender_id: str
    recipient_ids: tuple[str, ...]
    channel: Literal["public", "private"]
    available_at: int
    payload: Record
    stream_key: str | None = None


@dataclass(frozen=True, kw_only=True)
class DeliveryEntry(Record):
    message: DeliveryEnvelope
    status: Literal["pending", "delivered", "held"] = "pending"
    delivered_at: int | None = None


@dataclass(frozen=True, kw_only=True)
class DeliveryState(Record):
    entries: tuple[DeliveryEntry, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Deliver(Record):
    message_id: str


class DeliveryStore:
    @staticmethod
    def publish(state: DeliveryState, message: DeliveryEnvelope, actors: frozenset[str], *,
                allow_empty: bool = False) -> DeliveryState:
        if not message.message_id or message.available_at < 0 or message.stream_key == "":
            raise ValueError("invalid message identity or availability")
        if (not message.recipient_ids and not allow_empty) or len(set(message.recipient_ids)) != len(message.recipient_ids):
            raise ValueError("message recipients must be nonempty and unique")
        if not set(message.recipient_ids) <= actors:
            raise ValueError("unknown message recipient")
        if message.channel == "private" and len(message.recipient_ids) != 1:
            raise ValueError("private delivery must have exactly one recipient")
        if any(e.message.message_id == message.message_id for e in state.entries):
            raise ValueError("duplicate message ID")
        return DeliveryState(entries=state.entries + (DeliveryEntry(message=message),))

    @staticmethod
    def deliver(state: DeliveryState, message_id: str, now: int) -> DeliveryState:
        target = next((e for e in state.entries if e.message.message_id == message_id), None)
        if target is None:
            raise ValueError("unknown delivery")
        if now < target.message.available_at:
            raise ValueError("early delivery")
        if target.status != "pending":
            return state
        return DeliveryState(entries=tuple(
            replace(e, status="delivered", delivered_at=now) if e.message.message_id == message_id else e
            for e in state.entries
        ))

    @staticmethod
    def view(state: DeliveryState, actor_id: str, now: int) -> AgentView:
        visible = [e.message for e in state.entries
                   if e.status == "delivered" and e.delivered_at is not None and e.delivered_at <= now
                   and e.message.available_at <= now
                   and actor_id in e.message.recipient_ids]
        latest = {(m.sender_id, m.channel, m.stream_key): m.message_id for m in visible if m.stream_key is not None}
        visible = [m for m in visible if m.stream_key is None or
                   latest[m.sender_id, m.channel, m.stream_key] == m.message_id]
        return AgentView(
            actor_id=actor_id, as_of_time_us=now,
            public_data=tuple(m.payload for m in visible if m.channel == "public"),
            private_data=tuple(m.payload for m in visible if m.channel == "private"),
        )


@dataclass(frozen=True, kw_only=True)
class HoldResult(Record):
    state: DeliveryState
    applied: bool
    reason_code: str


def hold(state: DeliveryState, message_id: str) -> HoldResult:
    target = next((e for e in state.entries if e.message.message_id == message_id), None)
    if target is None:
        return HoldResult(state=state, applied=False, reason_code="not_found")
    if target.status != "pending":
        return HoldResult(state=state, applied=False,
                          reason_code="too_late" if target.status == "delivered" else "already_held")
    return HoldResult(state=DeliveryState(entries=tuple(
        replace(e, status="held") if e.message.message_id == message_id else e for e in state.entries
    )), applied=True, reason_code="held")


@dataclass(frozen=True, kw_only=True)
class DeliveryOutcome(Record):
    message_id: str
    delivered: bool
    reason_code: str
