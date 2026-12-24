"""Installed deterministic cooperative scenario pack."""
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig
from quorum.core.contracts import AgentPolicy, AgentView, Phase, Record, ScheduledRequest
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import RunExecutor, ScenarioPlugin
from quorum.core.metrics import RoundMetric
from quorum.core.models import ModelCallRecord
from quorum.core.presentation import EventSummary, ScenarioPresentation, StateFact
from quorum.core.research_presentation import ViewDefinition
from quorum.packs.cooperative.agents import Coordinator, Critic, Idle, Worker
from quorum.packs.cooperative.protocol import Config, Signal, State
from quorum.packs.cooperative.scenario import register, spaces


class CooperativePlugin(ScenarioPlugin):
    presentation_payload_versions = {"cooperative.evaluate": (1, 2)}
    def round_metrics(self, state: Record, views: tuple[AgentView, ...], time_us: int,
                      round_index: int, config: RunConfig) -> tuple[RoundMetric, ...]:
        from quorum.packs.cooperative.presentation import round_metrics
        return round_metrics(cast(State, state))

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        from quorum.packs.cooperative.baselines import arms
        return arms(config)

    def analyze(self, name: str, config: RunConfig, output: Path, execute: RunExecutor) -> Path:
        if name != "baselines":
            return super().analyze(name, config, output, execute)
        from quorum.packs.cooperative.baselines import analyze
        return analyze(self.resolve(config), output, execute)

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question="Did the workers and independent evaluator find a feasible schedule?",
            primary_metric="successful", context_metrics=("remaining_violations", "makespan", "time_to_solution_us", "evaluations"),
            limitations=("An unsuccessful search does not prove that no feasible solution exists.",))

    def presentation(self) -> ScenarioPresentation:
        from quorum.packs.cooperative.presentation import presentation
        return presentation()

    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        from quorum.packs.cooperative.presentation import event_summary
        return event_summary(kind, payload)

    def state_facts(self, snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
        from quorum.packs.cooperative.presentation import state_facts
        return state_facts(snapshot)

    def artifacts(self, engine: Engine) -> dict[str, str]:
        from quorum.packs.cooperative.presentation import artifacts
        return artifacts(cast(State, engine.state))

    def source_roots(self) -> tuple[Path, ...]:
        return (Path(__file__).parent,)

    def validate(self, config: RunConfig) -> Config:
        params = dict(config.scenario_params)
        if isinstance(params.get("workers"), list):
            params["workers"] = tuple(params["workers"])
        cfg = Config(**params)
        roles = {"coordinator": "coordinator", **dict.fromkeys(cfg.workers, "worker")}
        if cfg.critic:
            roles["critic"] = "critic"
        if set(roles) != {a.actor_id for a in config.actors}:
            raise ValueError("actors must match configured cooperative roles")
        if any(a.policy not in {roles[a.actor_id], "idle"} or a.params for a in config.actors):
            raise ValueError("invalid cooperative policy or policy parameters")
        if config.engine.information_spaces is not None and not config.engine.information_spaces.same_structure(spaces(cfg)):
            raise ValueError("cooperative spaces are pack-owned; topology cannot be overridden")
        if config.engine.end_time_us - config.engine.start_time_us < 2:
            raise ValueError("cooperative horizon needs at least two microseconds")
        return cfg

    def resolve(self, config: RunConfig) -> RunConfig:
        cfg = self.validate(config)
        data = config.model_dump()
        data["scenario_params"] = asdict(cfg)
        data["engine"]["information_spaces"] = (config.engine.information_spaces or spaces(cfg)).model_dump()
        for actor in data["actors"]:
            if actor["latency_us"] is None:
                actor["latency_us"] = 1
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        if recorded:
            raise ValueError("deterministic cooperative pack cannot consume model calls")
        config = self.resolve(config)
        cfg = self.validate(config)
        registry = core_registry()
        register(registry, self)
        policies: dict[str, type[AgentPolicy]] = {
            "coordinator": Coordinator, "worker": Worker, "critic": Critic, "idle": Idle}
        engine = Engine(config.engine, registry, "cooperative", cfg,
            namespace=config.run_id, episode_id=config.episode_id,
            actors=tuple(ActorBinding(a.actor_id, policies[a.policy](), latency_us=a.latency_us or 0)
                         for a in config.actors))
        engine.scheduler.schedule(ScheduledRequest(due_time_us=config.engine.end_time_us - 1,
            phase=Phase.CONTROL, kind="cooperative.signal", payload=Signal(name="timeout")))
        engine.continue_decisions = lambda state: cast(State, state).outcome == "pending"
        return engine
