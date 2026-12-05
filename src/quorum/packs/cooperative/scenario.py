"""Engine adapter: authenticated actions publish immutable information-space records."""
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
from quorum.core.extensions import ArtifactExporter
from quorum.core.registry import Registry
from quorum.core.space_config import InformationSpaceConfig, SpaceConfig
from quorum.core.spaces import SpaceWrite
from quorum.packs.cooperative.evaluation import Evaluation
from quorum.packs.cooperative.protocol import (
    Assessment,
    Assignment,
    Candidate,
    Checked,
    Config,
    Finish,
    Metrics,
    RequestReview,
    Review,
    ReviewBundle,
    Select,
    Signal,
    State,
    Status,
    apply,
    current,
)
from quorum.packs.cooperative.task import Job, Slot, Task, fixture

ACTIONS: dict[str, type[Record]] = {"assign": Assignment, "submit": Candidate, "request_review": RequestReview,
           "review": Review, "evaluate": Select, "finish": Finish, "signal": Signal}


def spaces(config: Config) -> InformationSpaceConfig:
    # Writes go through role-validated domain actions. Direct space.write is denied.
    members = ["coordinator", *config.workers, *(["critic"] if config.critic else [])]
    pairs = [("task", members), ("control", ["coordinator"]), ("evaluation", ["coordinator"])]
    pairs += [(f"worker_{worker}", ["coordinator", worker]) for worker in config.workers]
    if config.critic:
        pairs.append(("review", ["coordinator", "critic"]))
    return InformationSpaceConfig(spaces=[SpaceConfig(space_id=name, readers=readers,
        system_write=True) for name, readers in pairs])


def publish(space_id: str, payload: Record) -> DomainEvent:
    return DomainEvent(kind="core.space_write", payload=SpaceWrite(
        space_id=space_id, kind=f"cooperative.{type(payload).__name__}", payload=payload))


class CooperativeScenario:
    def initialize(self, config: Record, context: InitialContext) -> Record:
        cfg = cast(Config, config)
        self.start = context.start_time_us
        return State(config=cfg, task=fixture(cfg.fixture), started_at_us=self.start)

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        return (ScheduledRequest(due_time_us=self.start, phase=Phase.CONTROL,
                kind="cooperative.signal", payload=Signal(name="start")),)

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        return AgentView(actor_id=actor_id, as_of_time_us=as_of)

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        if (not command.kind.startswith("cooperative.")
                or ACTIONS.get(command.kind.removeprefix("cooperative.")) is not type(command.payload)):
            return ValidationResult(accepted=False, reason_code="unknown_action")
        try:
            apply(cast(State, state), command.actor_id, command.payload)
        except ValueError as exc:
            return ValidationResult(accepted=False, reason_code=str(exc))
        return ValidationResult(accepted=True)

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        old = cast(State, state)
        action = command.payload
        new = apply(old, command.actor_id, action)
        if old.outcome != "pending":
            return TransitionResult(next_state=old)
        if (isinstance(action, Select) and new.evaluations[-1].result.feasible
                and old.first_solution_at_us is None):
            new = replace(new, first_solution_at_us=command.due_time_us)
        if new.outcome != "pending":
            new = replace(new, finished_at_us=command.due_time_us)
        events: list[DomainEvent] = []
        if isinstance(action, Signal) and action.name == "start":
            events.append(publish("task", old.task))
            events.append(publish("control", old.config))
        elif isinstance(action, Assignment):
            for worker in old.config.workers:
                events.append(publish(f"worker_{worker}", action))
                if action.repair and old.evaluations:
                    events.append(publish(f"worker_{worker}", old.evaluations[-1]))
                    if old.reviews:
                        events.append(publish(f"worker_{worker}", old.reviews[-1]))
        elif isinstance(action, Candidate):
            events.append(publish(f"worker_{action.worker}", action))
        elif isinstance(action, RequestReview):
            events.append(publish("review", ReviewBundle(round=old.round,
                candidates=tuple(sorted(current(old), key=lambda c: c.worker)))))
        elif isinstance(action, Review):
            events.append(publish("review", action))
        elif isinstance(action, Select):
            events.append(publish("evaluation", new.evaluations[-1]))
            events.append(DomainEvent(kind="cooperative.checked", payload=new.evaluations[-1]))
        if not isinstance(action, Signal):
            events.append(DomainEvent(kind=command.kind, payload=action))
        events.append(publish("control", Status(phase=new.phase, round=new.round,
            actions=new.actions, outcome=new.outcome)))
        if new.outcome != "pending":
            events.append(publish("task", Status(phase=new.phase, round=new.round,
                actions=new.actions, outcome=new.outcome)))
        events.append(DomainEvent(kind="cooperative.progress", payload=Status(
            phase=new.phase, round=new.round, actions=new.actions, outcome=new.outcome)))
        return TransitionResult(next_state=new, events=tuple(events))

    def assert_invariants(self, state: Record) -> None:
        s = cast(State, state)
        keys = [(c.worker, c.round) for c in s.candidates]
        if len(keys) != len(set(keys)) or s.actions > s.config.max_actions or s.round > s.config.max_rounds:
            raise ValueError("workflow invariant violated")
        if s.outcome == "successful" and (not s.evaluations or not s.evaluations[-1].result.feasible):
            raise ValueError("unverified success")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        s = cast(State, state)
        return Metrics(successful=int(s.outcome == "successful"),
            makespan=s.evaluations[-1].result.makespan if s.evaluations else None,
            actions=s.actions, evaluations=len(s.evaluations), revisions=max(0, s.round - 1),
            outcome=s.outcome,
            time_to_solution_us=s.first_solution_at_us - s.started_at_us if s.first_solution_at_us is not None else None,
            time_to_finish_us=s.finished_at_us - s.started_at_us if s.finished_at_us is not None else None,
            remaining_violations=len(s.evaluations[-1].result.violations) if s.evaluations else None)

    def serialize_state(self, state: Record) -> Record:
        return state


def register(registry: Registry, artifacts: ArtifactExporter | None = None) -> None:
    for cls in (Job, Slot, Task, Evaluation, Config, Assignment, Candidate, RequestReview,
                ReviewBundle, Assessment, Review, Select, Checked, Finish, Signal, Status, State, Metrics):
        registry.codec.register(cls)
    registry.scenario("cooperative", Config, CooperativeScenario, artifacts=artifacts)
    for name, action_type in ACTIONS.items():
        registry.action(f"cooperative.{name}", action_type)
        registry.event(f"cooperative.{name}", action_type)
    registry.event("cooperative.checked", Checked)
    registry.event("cooperative.progress", Status)
