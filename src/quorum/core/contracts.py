"""Immutable, validated records at framework boundaries."""
import math
from dataclasses import dataclass, fields
from enum import IntEnum
from typing import TYPE_CHECKING, ClassVar, Protocol, get_type_hints

from pydantic import TypeAdapter

if TYPE_CHECKING:
    import random

    from quorum.core.models import ModelRequest, ModelResult


def immutable(value: object) -> None:
    if type(value) is float and not math.isfinite(value):
        raise ValueError("nonfinite record value")
    if value is None or type(value) in (str, int, float, bool) or isinstance(value, IntEnum):
        return
    if isinstance(value, Record):
        for field in fields(value):
            immutable(getattr(value, field.name))
        return
    if isinstance(value, (tuple, frozenset)):
        for item in value:
            immutable(item)
        return
    raise TypeError(f"mutable or unsupported record value: {type(value).__name__}")


@dataclass(frozen=True, kw_only=True)
class Record:
    schema_version: ClassVar[int] = 1

    def __post_init__(self) -> None:
        for name, adapter in record_adapters(type(self)):
            value = getattr(self, name)
            adapter.validate_python(value, strict=True)
            immutable(value)


_ADAPTERS: dict[type[Record], tuple[tuple[str, TypeAdapter[object]], ...]] = {}


def record_adapters(record_type: type[Record]) -> tuple[tuple[str, TypeAdapter[object]], ...]:
    if record_type not in _ADAPTERS:
        hints = get_type_hints(record_type)
        _ADAPTERS[record_type] = tuple((field.name, TypeAdapter(hints[field.name])) for field in fields(record_type))
    return _ADAPTERS[record_type]


class Phase(IntEnum):
    CONTROL = 1
    SESSION = 2
    DELIVERY = 3
    DECISION = 4
    ACTION = 5
    MODERATION = 6
    METRICS = 7


@dataclass(frozen=True, kw_only=True)
class Proposal(Record):
    kind: str
    payload: Record
    client_action_id: str


@dataclass(frozen=True, kw_only=True)
class CommandEnvelope(Record):
    command_id: str
    actor_id: str | None
    due_time_us: int
    phase: Phase
    sequence: int
    causal_id: str | None
    kind: str
    payload: Record
    client_action_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class EventEnvelope(Record):
    event_id: str
    time_us: int
    phase: Phase
    sequence: int
    causal_id: str | None
    kind: str
    payload: Record
    actor_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class ScheduledRequest(Record):
    due_time_us: int
    phase: Phase
    kind: str
    payload: Record
    actor_id: str | None = None
    causal_id: str | None = None
    client_action_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class ValidationResult(Record):
    accepted: bool
    reason_code: str | None = None


@dataclass(frozen=True, kw_only=True)
class DomainEvent(Record):
    kind: str
    payload: Record


@dataclass(frozen=True, kw_only=True)
class TransitionResult(Record):
    next_state: Record
    events: tuple[DomainEvent, ...] = ()
    scheduled_requests: tuple[ScheduledRequest, ...] = ()
    failure_reason: str | None = None


@dataclass(frozen=True, kw_only=True)
class AgentView(Record):
    actor_id: str
    as_of_time_us: int
    public_data: tuple[Record, ...] = ()
    private_data: tuple[Record, ...] = ()


@dataclass(frozen=True, kw_only=True)
class RunResult(Record):
    status: str
    final_hash: str
    processed_events: int
    error: str | None = None


@dataclass(frozen=True, kw_only=True)
class InitialContext(Record):
    seed: int
    start_time_us: int
    end_time_us: int


class ModelClient(Protocol):
    def complete(self, request: "ModelRequest") -> "ModelResult": ...


class DecisionContext(Protocol):
    @property
    def time_us(self) -> int: ...
    @property
    def decision_index(self) -> int: ...
    @property
    def rng(self) -> "random.Random": ...
    @property
    def models(self) -> ModelClient | None: ...


class AgentPolicy(Protocol):
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]: ...


class ScenarioProtocol(Protocol):
    def initialize(self, config: Record, context: InitialContext) -> Record: ...
    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]: ...
    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView: ...
    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult: ...
    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult: ...
    def assert_invariants(self, state: Record) -> None: ...
    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record: ...
    def serialize_state(self, state: Record) -> Record: ...
