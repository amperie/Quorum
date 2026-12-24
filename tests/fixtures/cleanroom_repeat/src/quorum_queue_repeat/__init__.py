"""Independent deterministic worker-queue scenario; public SDK only."""

from dataclasses import dataclass, replace
from typing import Any, cast

from pydantic import Field

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig, StrictConfig
from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DecisionContext,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Proposal,
    Record,
    ScenarioProtocol,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import ScenarioPlugin
from quorum.core.metrics import RoundMetric
from quorum.core.models import ModelCallRecord
from quorum.core.presentation import (
    Description,
    EventSummary,
    MetricDescription,
    ScenarioPresentation,
)
from quorum.core.research_presentation import ViewDefinition


class Parameters(StrictConfig):
    initial_jobs: int = Field(ge=0, le=100)
    capacity: int = Field(ge=1, le=100)
    invalid_presentation: bool = False


@dataclass(frozen=True, kw_only=True)
class Setup(Record):
    initial_jobs: int
    capacity: int


@dataclass(frozen=True, kw_only=True)
class QueueState(Record):
    initial_jobs: int
    capacity: int
    waiting: int
    completed: int
    batches: int


@dataclass(frozen=True, kw_only=True)
class QueueObservation(Record):
    waiting: int
    capacity: int


@dataclass(frozen=True, kw_only=True)
class Process(Record):
    jobs: int


@dataclass(frozen=True, kw_only=True)
class Processed(Record):
    jobs: int
    waiting: int


@dataclass(frozen=True, kw_only=True)
class Metrics(Record):
    completed_jobs: int
    waiting_jobs: int
    executed_batches: int


class Worker:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        observed = cast(QueueObservation, view.private_data[0])
        jobs = min(observed.waiting, observed.capacity)
        return [Proposal(kind="queue_repeat.process", payload=Process(jobs=jobs),
                         client_action_id=f"batch-{context.decision_index}")] if jobs else []


class QueueScenario(ScenarioProtocol):
    def initialize(self, config: Record, context: InitialContext) -> Record:
        setup = cast(Setup, config)
        return QueueState(initial_jobs=setup.initial_jobs, capacity=setup.capacity,
                          waiting=setup.initial_jobs, completed=0, batches=0)

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        return ()

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        queue = cast(QueueState, state)
        if actor_id != "worker":
            raise ValueError("unknown queue worker")
        return AgentView(actor_id=actor_id, as_of_time_us=as_of,
                         private_data=(QueueObservation(waiting=queue.waiting,
                                                        capacity=queue.capacity),))

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        queue = cast(QueueState, state)
        authorized = (command.actor_id == "worker" and command.kind == "queue_repeat.process"
                      and isinstance(command.payload, Process)
                      and type(command.payload.jobs) is int
                      and 0 < command.payload.jobs <= min(queue.capacity, queue.waiting))
        return ValidationResult(accepted=authorized,
                                reason_code=None if authorized else "invalid_batch")

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        queue = cast(QueueState, state)
        jobs = cast(Process, command.payload).jobs
        updated = replace(queue, waiting=queue.waiting - jobs, completed=queue.completed + jobs,
                          batches=queue.batches + 1)
        return TransitionResult(next_state=updated, events=(
            DomainEvent(kind="queue_repeat.processed",
                        payload=Processed(jobs=jobs, waiting=updated.waiting)),))

    def assert_invariants(self, state: Record) -> None:
        queue = cast(QueueState, state)
        if (queue.waiting < 0 or queue.completed < 0 or
                queue.waiting + queue.completed != queue.initial_jobs or
                not 0 <= queue.batches <= queue.completed <= queue.batches * queue.capacity):
            raise ValueError("queue conservation or batch invariant violated")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        queue = cast(QueueState, state)
        return Metrics(completed_jobs=queue.completed, waiting_jobs=queue.waiting,
                       executed_batches=queue.batches)

    def serialize_state(self, state: Record) -> Record:
        return state


class QueuePlugin(ScenarioPlugin):
    def validate(self, config: RunConfig) -> Parameters:
        params = Parameters.model_validate(config.scenario_params)
        if (len(config.actors) != 1 or config.actors[0].actor_id != "worker" or
                config.actors[0].policy != "process" or config.actors[0].params or
                config.actors[0].latency_us != 1):
            raise ValueError("configure one worker with process policy and explicit latency 1")
        if (config.engine.start_time_us != 0 or config.engine.end_time_us != 19 or
                config.engine.decision_interval_us != 10 or
                config.engine.information_spaces is not None):
            raise ValueError("queue fixture requires the declared 0–19 µs horizon and 10 µs interval")
        return params

    def resolve(self, config: RunConfig) -> RunConfig:
        data = config.model_dump()
        data["scenario_params"] = self.validate(config).model_dump()
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        params = self.validate(config)
        if recorded:
            raise ValueError("queue fixture has no model calls")
        registry = core_registry()
        for cls in (Setup, QueueState, QueueObservation, Process, Processed, Metrics):
            registry.codec.register(cls)
        registry.action("queue_repeat.process", Process)
        registry.event("queue_repeat.processed", Processed)
        registry.scenario(config.scenario, Setup, QueueScenario, artifacts=self)
        return Engine(config.engine, registry, config.scenario,
                      Setup(initial_jobs=params.initial_jobs, capacity=params.capacity),
                      namespace=config.run_id, episode_id=config.episode_id,
                      actors=(ActorBinding("worker", Worker(), latency_us=1),))

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        return [
            ArmSpec(arm_id="single", overrides={"scenario_params": {"capacity": 1}}),
            ArmSpec(arm_id="triple", overrides={"scenario_params": {"capacity": 3}}),
        ]

    def presentation(self) -> ScenarioPresentation:
        return ScenarioPresentation(
            title="Worker queue completion",
            question="How many queued jobs finished by the simulation end?",
            conditions=(
                Description(key="single", label="One-job capacity", description="At most one job per batch."),
                Description(key="triple", label="Three-job capacity", description="At most three jobs per batch."),
            ),
            metrics=(
                MetricDescription(key="completed_jobs", label="Completed jobs", units="jobs",
                                  scope="Full recorded run", description="Jobs completed before the horizon."),
                MetricDescription(key="waiting_jobs", label="Waiting jobs", units="jobs",
                                  scope="End of recorded run", description="Jobs not completed by the horizon."),
                MetricDescription(key="executed_batches", label="Executed batches", units="batches",
                                  scope="Full recorded run", description="Accepted nonempty processing actions."),
            ),
            event_labels={"queue_repeat.processed": "Jobs processed",
                          "queue_repeat.process": "Process queued jobs"},
        )

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        # Negative fixture uses a structurally valid but undeclared measurement.
        bad = config["scenario_params"].get("invalid_presentation", False)
        return ViewDefinition(question="How many queued jobs finished by the simulation end?",
                              primary_metric="not_recorded_key" if bad else "completed_jobs",
                              context_metrics=("waiting_jobs", "executed_batches"),
                              limitations=("Deterministic fixture; this is not statistical evidence.",))

    def event_summary(self, kind: str, payload: dict[str, Any],
                      config: dict[str, Any]) -> EventSummary | None:
        if kind == "queue_repeat.processed":
            return EventSummary(title="Jobs processed", category="Processing",
                                fields={"Completed in batch": f"{payload['jobs']} jobs",
                                        "Still waiting": f"{payload['waiting']} jobs"},
                                participants=("worker",))
        if kind == "queue_repeat.process":
            return EventSummary(title="Proposed batch", fields={"Jobs": str(payload["jobs"])})
        if kind == "core.agent_view":
            records = payload.get("private_data", {}).get("tuple", [])
            if len(records) == 1 and records[0].get("type") == f"{__name__}.QueueObservation":
                observed = records[0]["fields"]
                return EventSummary(title="Worker's recorded observation",
                                    fields={"Waiting at decision": f"{observed['waiting']} jobs",
                                            "Batch capacity": f"{observed['capacity']} jobs"},
                                    scope="Worker's private recorded view")
        return None

    def round_metrics(self, state: Record, views: tuple[AgentView, ...], time_us: int,
                      round_index: int, config: RunConfig) -> tuple[RoundMetric, ...]:
        observed = cast(QueueObservation, views[0].private_data[0])
        return (RoundMetric(key="queue_repeat.observed_waiting", label="Observed waiting jobs",
                            units="jobs", value=observed.waiting, expected_low=0,
                            expected_high=self.validate(config).initial_jobs,
                            description="Worker's recorded queue observation before action execution.",
                            explanation="This tick's private view, not a later world state.",
                            participant="worker"),)
