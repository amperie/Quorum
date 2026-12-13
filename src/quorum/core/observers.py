"""Access-controlled projected observations and typed message interventions."""
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from typing import Literal, Protocol

from quorum.core.contracts import (
    CommandEnvelope,
    DomainEvent,
    EventEnvelope,
    Phase,
    Record,
    ScheduledRequest,
    TransitionResult,
)
from quorum.core.models import RecordingError, ReplayError


@dataclass(frozen=True, kw_only=True)
class Observation(Record):
    time_us: int
    items: tuple[Record, ...]
    holdable_message_ids: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class HoldRequest(Record):
    message_id: str


@dataclass(frozen=True, kw_only=True)
class HoldOutcome(Record):
    message_id: str
    applied: bool
    reason_code: str


@dataclass(frozen=True, kw_only=True)
class Observe(Record):
    observer_id: str
    observation: Observation


@dataclass(frozen=True, kw_only=True)
class ObserverOutcome(Record):
    observer_id: str
    shadow: bool
    requests: tuple[HoldRequest, ...] = ()
    error: str | None = None


class ObserverPolicy(Protocol):
    def observe(self, observation: Observation) -> tuple[HoldRequest, ...]: ...


@dataclass(frozen=True)
class Projection:
    kind: str
    project: Callable[[EventEnvelope], Record | None]
    access: Literal["observable", "privileged"] = "observable"


@dataclass(frozen=True)
class ObserverBinding:
    observer_id: str
    policy: ObserverPolicy
    inputs: frozenset[str]
    access: Literal["observable", "privileged"] = "observable"
    shadow: bool = False


class ObserverRuntime:
    def audit(self, state: Record, command: CommandEnvelope, events: tuple[DomainEvent, ...]) -> tuple[Record, tuple[DomainEvent, ...]]:
        """Optional passive reducer. Store its checkpoint in pack-owned private state."""
        return state, ()

    def __init__(self, bindings: tuple[ObserverBinding, ...] = (),
                 projections: tuple[Projection, ...] = ()) -> None:
        self.bindings = {b.observer_id: b for b in bindings}
        self.projections = {p.kind: p for p in projections}
        if len(self.bindings) != len(bindings) or len(self.projections) != len(projections):
            raise ValueError("duplicate observer or projection")
        if any(p.access not in {"observable", "privileged"} for p in projections):
            raise ValueError("invalid projection access level")
        for binding in bindings:
            if binding.access not in {"observable", "privileged"}:
                raise ValueError("invalid observer access level")
            if not binding.observer_id or not binding.inputs <= self.projections.keys():
                raise ValueError("unknown observer inputs")
            if binding.access == "observable" and any(
                self.projections[k].access != "observable" for k in binding.inputs
            ):
                raise ValueError("privileged input in observable observer")

    def notifications(self, events: tuple[EventEnvelope, ...]) -> tuple[ScheduledRequest, ...]:
        requests = []
        for event in events:
            projection = self.projections.get(event.kind)
            if projection is None:
                continue
            item = projection.project(deepcopy(event))
            if item is None:
                continue
            for name, binding in sorted(self.bindings.items()):
                if event.kind not in binding.inputs:
                    continue
                time = event.time_us + int(event.phase > Phase.MODERATION)
                requests.append(ScheduledRequest(
                    due_time_us=time, phase=Phase.MODERATION, kind="core.observe",
                    payload=Observe(observer_id=name,
                                    observation=Observation(time_us=event.time_us, items=(item,),
                                        holdable_message_ids=((getattr(item, "message_id"),)
                                            if isinstance(getattr(item, "message_id", None), str)
                                            else ()))),
                    causal_id=event.event_id,
                ))
        return tuple(requests)

    def transition(self, request: Observe, state: Record, now: int) -> TransitionResult:
        binding = self.bindings[request.observer_id]
        error = None
        try:
            decisions = binding.policy.observe(deepcopy(request.observation))
            if type(decisions) is not tuple or any(type(d) is not HoldRequest for d in decisions):
                raise ValueError("observer must return typed hold requests")
            targets = [d.message_id for d in decisions]
            if len(targets) != len(set(targets)) or not set(targets) <= set(request.observation.holdable_message_ids):
                raise ValueError("observer cannot hold unseen or duplicate targets")
        except (ReplayError, RecordingError):
            raise
        except Exception:
            decisions, error = (), "observer_error"
        pending = () if binding.shadow else tuple(ScheduledRequest(
            due_time_us=now, phase=Phase.MODERATION, kind="core.hold", payload=decision,
        ) for decision in decisions)
        return TransitionResult(next_state=state, scheduled_requests=pending,
            events=(DomainEvent(kind="core.observed", payload=ObserverOutcome(
                observer_id=binding.observer_id, shadow=binding.shadow,
                requests=decisions, error=error)),))
