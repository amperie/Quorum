"""Transactional execution independent of any scenario domain."""
from copy import deepcopy
from dataclasses import dataclass
from typing import Protocol

from quorum.core.config import EngineConfig
from quorum.core.contracts import (
    CommandEnvelope,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Record,
    RunResult,
    TransitionResult,
    ValidationResult,
)
from quorum.core.registry import Registry
from quorum.core.scheduler import Scheduler, SchedulerSnapshot


@dataclass(frozen=True, kw_only=True)
class Rejection(Record):
    reason_code: str


@dataclass(frozen=True, kw_only=True)
class EngineSnapshot(Record):
    state: Record
    scheduler: SchedulerSnapshot
    next_event_sequence: int
    seen_commands: frozenset[str]
    seen_actions: frozenset[tuple[str, str]]


@dataclass(frozen=True, kw_only=True)
class Commit(Record):
    sequence: int
    command: CommandEnvelope
    outcome: ValidationResult
    events: tuple[EventEnvelope, ...]
    scheduled: tuple[CommandEnvelope, ...]
    state_hash: str


class CommitSink(Protocol):
    def append(self, commit: Commit) -> None: ...


class Engine:
    def __init__(self, config: EngineConfig, registry: Registry, scenario_name: str,
                 scenario_config: Record, sink: CommitSink | None = None,
                 namespace: str = "run") -> None:
        registration = registry.scenarios.get(scenario_name)
        if registration is None or type(scenario_config) is not registration.config_type:
            raise ValueError("unknown scenario or incompatible configuration")
        registry.codec.dumps(scenario_config)
        self.config, self.registry, self.sink = config, registry, sink
        self.scenario = registration.factory()
        self.scheduler = Scheduler(config, namespace)
        self.state = self.scenario.initialize(
            scenario_config, InitialContext(seed=config.seed, start_time_us=config.start_time_us,
                                            end_time_us=config.end_time_us)
        )
        self.scenario.assert_invariants(deepcopy(self.state))
        self.registry.codec.dumps(self.state)
        for request in self.scenario.initial_schedule(deepcopy(self.state)):
            registry.validate_payload(request.kind, request.payload)
            self.scheduler.schedule(request)
        self.events: tuple[EventEnvelope, ...] = ()
        self.commits: list[Commit] = []
        self._seen_commands: frozenset[str] = frozenset()
        self._seen_actions: frozenset[tuple[str, str]] = frozenset()
        self._next_event_sequence = 0
        self._result: RunResult | None = None
        self.metrics_result: Record | None = None

    def snapshot(self) -> EngineSnapshot:
        return EngineSnapshot(
            state=self.state, scheduler=self.scheduler.snapshot(),
            next_event_sequence=self._next_event_sequence,
            seen_commands=self._seen_commands, seen_actions=self._seen_actions,
        )

    def step(self) -> bool:
        if self._result is not None:
            raise RuntimeError("run is already finalized")
        try:
            return self._step()
        except Exception as exc:
            self._result = RunResult(
                status="failed", final_hash=self.registry.codec.digest(self.snapshot()),
                processed_events=self.scheduler.processed_events,
                error=f"{type(exc).__name__}: {exc}",
            )
            raise

    def _step(self) -> bool:
        queue = self.scheduler.fork()
        command = queue.pop()
        if command is None:
            return False
        if command.command_id in self._seen_commands:
            raise ValueError("duplicate command ID")
        self.registry.validate_payload(command.kind, command.payload)
        action_key = (command.actor_id, command.client_action_id)
        duplicate = (command.actor_id is not None and command.client_action_id is not None
                     and action_key in self._seen_actions)
        outcome = (ValidationResult(accepted=False, reason_code="duplicate_action") if duplicate
                   else self.scenario.validate(deepcopy(self.state), command))
        next_state = self.state
        scheduled: tuple[CommandEnvelope, ...] = ()
        if outcome.accepted:
            transition = self.scenario.transition(deepcopy(self.state), command)
            if not isinstance(transition, TransitionResult):
                raise TypeError("scenario must return TransitionResult")
            next_state = transition.next_state
            self.registry.codec.dumps(next_state)
            self.scenario.assert_invariants(deepcopy(next_state))
            domain_events = transition.events
            pending = []
            for request in transition.scheduled_requests:
                self.registry.validate_payload(request.kind, request.payload)
                pending.append(queue.schedule(request))
            scheduled = tuple(pending)
        else:
            domain_events = (DomainEvent(kind="rejected", payload=Rejection(
                reason_code=outcome.reason_code or "rejected"
            )),)
        events = []
        sequence = self._next_event_sequence
        for event in domain_events:
            self.registry.validate_payload(event.kind, event.payload, event=True)
            events.append(EventEnvelope(
                event_id=f"{self.scheduler.namespace}:e:{sequence}", time_us=command.due_time_us,
                phase=command.phase, sequence=sequence, causal_id=command.command_id,
                actor_id=command.actor_id, kind=event.kind, payload=event.payload,
            ))
            sequence += 1
        seen_commands = self._seen_commands | {command.command_id}
        seen_actions = self._seen_actions
        if command.actor_id is not None and command.client_action_id is not None:
            seen_actions = seen_actions | {(command.actor_id, command.client_action_id)}
        candidate = EngineSnapshot(
            state=next_state, scheduler=queue.snapshot(), next_event_sequence=sequence,
            seen_commands=seen_commands, seen_actions=seen_actions,
        )
        commit = Commit(sequence=len(self.commits), command=command, outcome=outcome,
                        events=tuple(events), scheduled=scheduled,
                        state_hash=self.registry.codec.digest(candidate))
        # A sink must accept the complete transaction before it becomes visible.
        if self.sink is not None:
            self.sink.append(commit)
        self.state, self.scheduler = next_state, queue
        self._seen_commands, self._seen_actions = seen_commands, seen_actions
        self._next_event_sequence = sequence
        self.events += tuple(events)
        self.commits.append(commit)
        return True

    def run(self) -> RunResult:
        if self._result is not None:
            return self._result
        error = None
        try:
            while self.step():
                pass
            metrics = self.scenario.metrics(deepcopy(self.state), self.events)
            if not isinstance(metrics, Record):
                raise TypeError("scenario metrics must return a registered Record")
            self.registry.codec.dumps(metrics)
            self.metrics_result = metrics
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        self._result = RunResult(
            status="failed" if error else "completed",
            final_hash=self.registry.codec.digest(self.snapshot()),
            processed_events=self.scheduler.processed_events, error=error,
        )
        return self._result
