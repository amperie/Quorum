"""Immutable, validated records at framework boundaries."""
import math
from copy import deepcopy
from dataclasses import dataclass, fields
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Protocol, Self, get_type_hints

from pydantic import TypeAdapter

if TYPE_CHECKING:
    import random

    from quorum.core.models import ModelRequest, ModelResult


_RECORD_FIELDS: dict[type, tuple[str, ...]] = {}


def record_fields(cls: type) -> tuple[str, ...]:
    if cls not in _RECORD_FIELDS:
        _RECORD_FIELDS[cls] = tuple(field.name for field in fields(cls))
    return _RECORD_FIELDS[cls]


def immutable(value: object, checked: set[int] | None = None) -> None:
    if type(value) is float and not math.isfinite(value):
        raise ValueError("nonfinite record value")
    if value is None or type(value) in (str, int, float, bool) or isinstance(value, IntEnum):
        return
    if isinstance(value, Record):
        checked = set() if checked is None else checked
        if id(value) in checked:
            return
        for name in record_fields(type(value)):
            immutable(getattr(value, name), checked)
        checked.add(id(value))
        return
    if isinstance(value, (tuple, frozenset)):
        checked = set() if checked is None else checked
        for item in value:
            immutable(item, checked)
        return
    raise TypeError(f"mutable or unsupported record value: {type(value).__name__}")


@dataclass(frozen=True, kw_only=True)
class Record:
    schema_version: ClassVar[int] = 1

    def __post_init__(self) -> None:
        checked: set[int] = set()
        for name, adapter in record_adapters(type(self)):
            value = getattr(self, name)
            adapter.validate_python(value, strict=True)
            immutable(value, checked)

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        # Frozen records still need independent copies at untrusted hook boundaries.
        clone = object.__new__(type(self))
        memo[id(self)] = clone
        for name, value in self.__dict__.items():
            object.__setattr__(clone, name, deepcopy(value, memo))
        for name in record_fields(type(self)):
            if name not in self.__dict__:
                object.__setattr__(clone, name, deepcopy(getattr(self, name), memo))
        return clone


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
