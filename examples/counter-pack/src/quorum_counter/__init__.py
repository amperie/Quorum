"""Independent reference pack: only public framework interfaces are imported."""
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, cast

from pydantic import Field

from quorum.bootstrap import core_registry
from quorum.core.config import RunConfig, StrictConfig
from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    EventEnvelope,
    InitialContext,
    Phase,
    Record,
    ScenarioProtocol,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import RunExecutor, ScenarioPlugin
from quorum.core.models import ModelCallRecord
from quorum.core.scheduler import Scheduler, SchedulerSnapshot


class Parameters(StrictConfig):
    steps: int = Field(default=3, ge=0)
    increment: int = Field(default=1, ge=1)
    custom_scheduler: bool = False


@dataclass(frozen=True, kw_only=True)
class Setup(Record):
    steps: int
    increment: int


@dataclass(frozen=True, kw_only=True)
class State(Record):
    value: int
    remaining: int
    increment: int
    start: int


@dataclass(frozen=True, kw_only=True)
class Tick(Record):
    pass


class CounterScenario(ScenarioProtocol):
    def initialize(self, config: Record, context: InitialContext) -> Record:
        setup = cast(Setup, config)
        return State(value=0, remaining=setup.steps, increment=setup.increment,
                     start=context.start_time_us)

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        counter = cast(State, state)
        return (self.tick(counter.start),) if counter.remaining else ()

    @staticmethod
    def tick(time: int) -> ScheduledRequest:
        return ScheduledRequest(due_time_us=time, phase=Phase.ACTION,
                                kind="counter.tick", payload=Tick())

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        return AgentView(actor_id=actor_id, as_of_time_us=as_of, public_data=(state,))

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        return ValidationResult(accepted=command.kind == "counter.tick")

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        counter = cast(State, state)
        updated = replace(counter, value=counter.value + counter.increment,
                          remaining=counter.remaining - 1)
        return TransitionResult(next_state=updated,
            scheduled_requests=(self.tick(command.due_time_us + 1),) if updated.remaining else ())

    def assert_invariants(self, state: Record) -> None:
        counter = cast(State, state)
        if counter.value < 0 or counter.remaining < 0:
            raise ValueError("negative counter state")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        return state

    def serialize_state(self, state: Record) -> Record:
        return state


@dataclass(frozen=True, kw_only=True)
class CountingSnapshot(SchedulerSnapshot):
    history: tuple[int, ...]


class CountingScheduler(Scheduler):
    """Preserves core ordering while recording extra transactional queue state."""
    def __init__(self, config: Any, namespace: str = "run") -> None:
        super().__init__(config, namespace)
        self.history: list[int] = []

    def pop(self) -> CommandEnvelope | None:
        command = super().pop()
        if command is not None:
            self.history.append(command.sequence)
        return command

    def snapshot(self) -> SchedulerSnapshot:
        base = super().snapshot()
        return CountingSnapshot(**{f.name: getattr(base, f.name) for f in fields(base)},
                                history=tuple(self.history))


class CounterPlugin(ScenarioPlugin):
    def validate(self, config: RunConfig) -> Parameters:
        params = Parameters.model_validate(config.scenario_params)
        if config.actors:
            raise ValueError("counter has no agent policies")
        if params.steps > config.engine.end_time_us - config.engine.start_time_us:
            raise ValueError("counter steps exceed the simulation horizon")
        return params

    def resolve(self, config: RunConfig) -> RunConfig:
        data = config.model_dump()
        data["scenario_params"] = self.validate(config).model_dump()
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        params = self.validate(config)
        if recorded:
            raise ValueError("counter has no model calls")
        registry = core_registry()
        for cls in (Setup, State, Tick, CountingSnapshot):
            registry.codec.register(cls)
        registry.action("counter.tick", Tick)
        registry.scenario(config.scenario, Setup, CounterScenario, artifacts=self)
        scheduler = CountingScheduler(config.engine, config.run_id) if params.custom_scheduler else None
        return Engine(config.engine, registry, config.scenario,
                      Setup(steps=params.steps, increment=params.increment),
                      namespace=config.run_id, episode_id=config.episode_id, scheduler=scheduler)


class FullCounterPlugin(CounterPlugin):
    def artifacts(self, engine: Engine) -> dict[str, str]:
        return {"counter.txt": str(cast(State, engine.state).value) + "\n"}

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        return [ArmSpec(arm_id="one", overrides={"scenario_params": {"increment": 1}}),
                ArmSpec(arm_id="two", overrides={"scenario_params": {"increment": 2}})]

    def report(self, path: Path, manifest: dict[str, Any]) -> Path:
        target = path / "report.md"
        target.write_text(f"# Counter experiment\n\nStatus: {manifest['status']}\n", encoding="utf-8")
        return target

    def analyze(self, name: str, config: RunConfig, output: Path, execute: RunExecutor) -> Path:
        if name != "single":
            return super().analyze(name, config, output, execute)
        execute(config, output)
        return output / "counter.txt"
