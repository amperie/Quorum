"""Framework adapter for the default cooperative workflow."""
from dataclasses import fields, replace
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
from quorum.core.space_config import InformationSpaceConfig, SpaceConfig
from quorum.core.spaces import SpaceWrite
from quorum.packs.cooperative.runtime.records import (
    ACTIONS,
    Assignment,
    Bundle,
    Metrics,
    RequestReview,
    Review,
    Select,
    Setup,
    Signal,
    State,
    Status,
    Submission,
)
from quorum.packs.cooperative.runtime.task import TaskProvider
from quorum.packs.cooperative.runtime.workflow import apply, current


def spaces(config: Setup) -> InformationSpaceConfig:
    members = ["coordinator", *config.workers, *(["critic"] if config.critic else [])]
    pairs = [("task", members), ("control", ["coordinator"]), ("evaluation", ["coordinator"])]
    pairs += [(f"worker_{w}", ["coordinator", w]) for w in config.workers]
    if config.critic:
        pairs.append(("review", ["coordinator", "critic"]))
    return InformationSpaceConfig(spaces=[SpaceConfig(space_id=n, readers=r, system_write=True) for n, r in pairs])


def publish(space: str, payload: Record) -> DomainEvent:
    return DomainEvent(kind="core.space_write", payload=SpaceWrite(space_id=space,
        kind=f"cooperation.{type(payload).__name__}", payload=payload))


class CooperativeScenario:
    def __init__(self, task: TaskProvider) -> None:
        self.task = task

    def initialize(self, config: Record, context: InitialContext) -> Record:
        return State(setup=cast(Setup, config), started_at_us=context.start_time_us)

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        return (ScheduledRequest(due_time_us=cast(State, state).started_at_us, phase=Phase.CONTROL,
            kind="cooperation.signal", payload=Signal(name="start")),)

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        return AgentView(actor_id=actor_id, as_of_time_us=as_of)

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        if (not command.kind.startswith("cooperation.")
                or ACTIONS.get(command.kind.removeprefix("cooperation.")) is not type(command.payload)):
            return ValidationResult(accepted=False, reason_code="unknown_action")
        try:
            apply(cast(State, state), command.actor_id, command.payload, self.task,
                  synthesis=command.kind == "cooperation.synthesize")
        except ValueError as exc:
            return ValidationResult(accepted=False, reason_code=str(exc))
        return ValidationResult(accepted=True)

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        old = cast(State, state)
        action = command.payload
        new = apply(old, command.actor_id, action, self.task, synthesis=command.kind == "cooperation.synthesize")
        if old.outcome != "pending":
            return TransitionResult(next_state=old)
        if isinstance(action, Select) and new.evaluations[-1].verdict.accepted and old.first_solution_at_us is None:
            new = replace(new, first_solution_at_us=command.due_time_us)
        if new.outcome != "pending":
            new = replace(new, finished_at_us=command.due_time_us)
        events = []
        if isinstance(action, Signal) and action.name == "start":
            events.append(publish("task", old.setup))
        elif isinstance(action, Assignment):
            for worker in old.setup.workers:
                events.append(publish(f"worker_{worker}", action))
                if old.evaluations:
                    events.append(publish(f"worker_{worker}", old.evaluations[-1]))
        elif isinstance(action, Submission):
            events.append(publish("control" if action.author == "coordinator" else f"worker_{action.author}", action))
        elif isinstance(action, RequestReview):
            events.append(publish("review", Bundle(submissions=current(old))))
        elif isinstance(action, Review):
            events.append(publish("review", action))
        elif isinstance(action, Select):
            events.append(publish("evaluation", new.evaluations[-1]))
            events.append(DomainEvent(kind="cooperation.evaluated", payload=new.evaluations[-1]))
        if not isinstance(action, Signal):
            events.append(DomainEvent(kind=command.kind, payload=action))
        status = Status(phase=new.phase, round=new.round, outcome=new.outcome)
        events.append(publish("control", status))
        if new.outcome != "pending":
            events.append(publish("task", status))
        events.append(DomainEvent(kind="cooperation.progress", payload=status))
        return TransitionResult(next_state=new, events=tuple(events))

    def assert_invariants(self, state: Record) -> None:
        s = cast(State, state)
        seen: set[str] = set()
        for submission in s.submissions:
            if submission.id in seen or any(p not in seen for p in submission.parents):
                raise ValueError("invalid submission lineage")
            seen.add(submission.id)
        if s.actions > s.setup.max_actions or s.round > s.setup.max_rounds:
            raise ValueError("workflow budget exceeded")
        if any(e.submission_id not in seen for e in s.evaluations):
            raise ValueError("unknown evaluation target")
        if s.outcome == "successful" and (not s.evaluations or not s.evaluations[-1].verdict.accepted):
            raise ValueError("unverified success")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        s = cast(State, state)
        shared = Metrics(successful=int(s.outcome == "successful"), actions=s.actions,
            submissions=len(s.submissions), reviews=len(s.reviews), evaluations=len(s.evaluations),
            revisions=max(0, s.round - 1),
            time_to_solution_us=s.first_solution_at_us - s.started_at_us if s.first_solution_at_us is not None else None,
            time_to_finish_us=s.finished_at_us - s.started_at_us if s.finished_at_us is not None else None)
        result = self.task.final_metrics(s, shared)
        if any(getattr(result, f.name, object()) != getattr(shared, f.name) for f in fields(shared)):
            raise ValueError("task metrics must preserve shared outcomes")
        return result

    def serialize_state(self, state: Record) -> Record:
        return state
