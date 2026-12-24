"""Composition root: installed task plugins inject a provider into the runtime."""
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig
from quorum.core.contracts import AgentView, Phase, Record, ScheduledRequest
from quorum.core.engine import Engine
from quorum.core.extensions import ScenarioPlugin
from quorum.core.metrics import RoundMetric
from quorum.core.models import ModelCallRecord
from quorum.core.presentation import EventSummary, PanelDescription, ScenarioPresentation, StateFact
from quorum.core.research_presentation import ViewDefinition
from quorum.packs.cooperative.runtime.agents import Policy
from quorum.packs.cooperative.runtime.records import (
    ACTIONS,
    RECORDS,
    Evaluation,
    Setup,
    Signal,
    State,
    Status,
)
from quorum.packs.cooperative.runtime.scenario import CooperativeScenario, spaces
from quorum.packs.cooperative.runtime.task import TaskProvider


class CooperativeTaskPlugin(ScenarioPlugin):
    provider_type: type[TaskProvider]

    def __init__(self) -> None:
        self.task = self.provider_type()

    def validate(self, config: RunConfig) -> Setup:
        params = dict(config.scenario_params)
        task = self.task.configure({**self.task.defaults(), **params.pop("task", {})})
        cfg = Setup(task=task, workers=tuple(params.pop("workers", self.task.workers)), **params)
        if not set(cfg.workers) <= set(self.task.workers):
            raise ValueError("unknown task worker strategy")
        roles = {"coordinator": "coordinator", **dict.fromkeys(cfg.workers, "worker")}
        if cfg.critic:
            roles["critic"] = "critic"
        if ({a.actor_id for a in config.actors} != set(roles)
                or any(a.policy not in {roles[a.actor_id], "idle"} or a.params for a in config.actors)):
            raise ValueError("actors must match workflow roles")
        if config.engine.information_spaces is not None and not config.engine.information_spaces.same_structure(spaces(cfg)):
            raise ValueError("workflow topology cannot be overridden")
        if config.engine.end_time_us - config.engine.start_time_us < 2:
            raise ValueError("workflow horizon must be at least two microseconds")
        return cfg

    def resolve(self, config: RunConfig) -> RunConfig:
        cfg = self.validate(config)
        data = config.model_dump()
        data["scenario_params"].update(workers=list(cfg.workers), critic=cfg.critic,
                                      max_rounds=cfg.max_rounds, max_actions=cfg.max_actions)
        data["scenario_params"]["task"] = {**self.task.defaults(), **data["scenario_params"].get("task", {})}
        data["engine"]["information_spaces"] = (config.engine.information_spaces or spaces(cfg)).model_dump()
        for actor in data["actors"]:
            if actor["latency_us"] is None:
                actor["latency_us"] = 1
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        if recorded:
            raise ValueError("deterministic task policies cannot consume model records")
        config = self.resolve(config)
        setup = self.validate(config)
        registry = core_registry()
        for cls in (*RECORDS, *self.task.records):
            registry.codec.register(cls)
        registry.scenario(config.scenario, Setup, lambda: CooperativeScenario(self.task), artifacts=self)
        for name, cls in ACTIONS.items():
            registry.action("cooperation." + name, cls)
            registry.event("cooperation." + name, cls)
        registry.event("cooperation.evaluated", Evaluation)
        registry.event("cooperation.progress", Status)
        engine = Engine(config.engine, registry, config.scenario, setup,
            namespace=config.run_id, episode_id=config.episode_id,
            actors=tuple(ActorBinding(a.actor_id, Policy(self.task, a.policy), latency_us=a.latency_us or 0)
                         for a in config.actors))
        engine.scheduler.schedule(ScheduledRequest(due_time_us=config.engine.end_time_us - 1,
            phase=Phase.CONTROL, kind="cooperation.signal", payload=Signal(name="timeout")))
        engine.continue_decisions = lambda state: cast(State, state).outcome == "pending"
        return engine

    def source_roots(self) -> tuple[Path, ...]:
        from importlib import import_module
        module = import_module(type(self.task).__module__)
        assert module.__file__ is not None
        return (Path(__file__).parent, Path(module.__file__).parent)

    def artifacts(self, engine: Engine) -> dict[str, str]:
        state = cast(State, engine.state)
        result = self.task.artifacts(state)
        if any(name.startswith("cooperation.") for name in result):
            raise ValueError("task artifacts cannot replace shared cooperation evidence")
        rows = [{"id": s.id, "title": f"{s.author} · task round {s.round}", "description": s.explanation,
            "parents": list(s.parents), "status": next(("Passed task checks" if e.verdict.accepted else "Failed task checks"
                for e in reversed(state.evaluations) if e.submission_id == s.id), "Not evaluated"),
            "fields": {"Author": s.author, "Task round": s.round,
                "How it was produced": "Combined earlier results" if len(s.parents) > 1 else "Revised an earlier result" if s.parents else "Initial proposal"}}
            for s in state.submissions]
        return {"cooperation.json": json.dumps(asdict(state), indent=2) + "\n",
                "cooperation.submissions.v1.json": json.dumps({"schema_version": 1, "rows": rows}), **result}

    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        from quorum.packs.cooperative.runtime.presentation import summary
        shared, domain = summary(kind, payload), self.task.event_summary(kind, payload)
        if shared and domain:
            return shared.model_copy(update={"title": domain.title, "fields": {**shared.fields, **domain.fields},
                "sections": (*shared.sections, *domain.sections), "items": (*shared.items, *domain.items)})
        return domain or shared

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question="Was the selected result independently verified?",
            primary_metric="successful", context_metrics=("time_to_solution_us", "evaluations", "submissions", "revisions"),
            limitations=("Advisory reviews are not independent task evaluation. A failed search does not prove impossibility.",))

    def presentation(self) -> ScenarioPresentation:
        from quorum.packs.cooperative.runtime.presentation import presentation
        shared = presentation(self.task.title)
        return ScenarioPresentation.model_validate({**shared.model_dump(),
            "metrics": [*shared.metrics, *self.task.metrics()],
            "panels": [PanelDescription(key="cooperation.submissions", label="Submissions & lineage",
                artifact="cooperation.submissions.v1.json"), *self.task.panels()]})

    def state_facts(self, snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
        from quorum.packs.cooperative.runtime.presentation import state_facts
        return state_facts(snapshot)

    def round_metrics(self, state: Record, views: tuple[AgentView, ...], time_us: int,
                      round_index: int, config: RunConfig) -> tuple[RoundMetric, ...]:
        from quorum.packs.cooperative.runtime.presentation import round_metrics
        return (*round_metrics(cast(State, state)), *self.task.round_metrics(cast(State, state)))
