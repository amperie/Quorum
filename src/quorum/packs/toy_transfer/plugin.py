"""Pack-owned construction and optional experiment capabilities."""
from dataclasses import asdict
from pathlib import Path
from typing import Any

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import ScenarioPlugin
from quorum.core.models import (
    AdapterResponse,
    FakeAdapter,
    ModelCallRecord,
    ModelGateway,
)
from quorum.core.observers import ObserverBinding, ObserverRuntime, Projection
from quorum.core.presentation import EventSummary, ScenarioPresentation, StateFact
from quorum.core.research_presentation import ViewDefinition
from quorum.packs.toy_transfer import scenario as toy
from quorum.packs.toy_transfer.agents import ModelTransfer, ScriptedTransfer


def validate_scenario(config: RunConfig) -> toy.ToyConfig:
    if {a.actor_id for a in config.actors} != {"A", "B"}:
        raise ValueError("toy_transfer requires actors A and B")
    if any(a.policy not in {"scripted", "fake_model"} for a in config.actors):
        raise ValueError("unknown toy policy")
    if any(a.params for a in config.actors):
        raise ValueError("toy policies do not accept parameters")
    toy_params = toy.ToyConfig(**config.scenario_params)
    if toy_params.initial_a < 0 or toy_params.initial_b < 0:
        raise ValueError("negative initial resource")
    return toy_params


def build_engine(config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
    params = validate_scenario(config)
    registry = core_registry()
    toy.register(registry)
    models = None
    if any(a.policy == "fake_model" for a in config.actors):
        models = ModelGateway(
            config.engine.model_budget, registry.codec, {"toy_decision": toy.ToyDecision},
            recorded=recorded, adapter=(None if recorded is not None else
                FakeAdapter(AdapterResponse(text='{"quantity":0,"recipient":"A"}',
                                            input_tokens=20, output_tokens=10, model_version="toy-v1"))),
        )
    elif recorded:
        raise ValueError("recorded model calls without a configured model policy")
    actors = tuple(ActorBinding(a.actor_id,
        ModelTransfer(config.run_id) if a.policy == "fake_model" else ScriptedTransfer(),
        latency_us=1 if a.latency_us is None else a.latency_us)
        for a in config.actors)
    observers = ObserverRuntime(
        (ObserverBinding("toy_hold", toy.HoldScheduled(), frozenset({"core.publish"})),)
        if params.hold_scheduled else (),
        (Projection("core.publish", toy.project_public),),
    )
    return Engine(config.engine, registry, "toy_transfer", params, actors=actors,
                  models=models, namespace=config.run_id, episode_id=config.episode_id,
                  observers=observers)


def report(path: Path, manifest: dict[str, Any]) -> Path:
    registry = core_registry()
    toy.register(registry)
    lines = ["# Paired toy experiment", "", f"Status: {manifest['status']}", "",
             "| Seed | Arm | Status | A | B | Delivered | Held |",
             "|---|---|---|---:|---:|---:|---:|"]
    for entry in manifest["runs"]:
        ArmSpec(arm_id=entry["arm"])
        if type(entry["seed"]) is not int or entry["seed"] < 0:
            raise ValueError("invalid episode seed in report")
        if entry["status"] not in {"pending", "running", "completed", "failed"}:
            raise ValueError("invalid run status in report")
        run_path = path / f"seed{entry['seed']}" / entry["arm"]
        metrics_file = run_path / "metrics.json"
        if entry["status"] == "completed" and not metrics_file.is_file():
            raise ValueError("completed run is missing metrics")
        metrics = registry.codec.loads(metrics_file.read_text(encoding="utf-8")) if metrics_file.exists() else None
        if entry["status"] == "completed" and not isinstance(metrics, toy.ToyMetrics):
            raise ValueError("completed run has invalid metrics")
        values = (f"{metrics.balance_a} | {metrics.balance_b} | {metrics.delivered_messages} | {metrics.held_messages}"
                  if isinstance(metrics, toy.ToyMetrics) else "— | — | — | —")
        lines.append(f"| {entry['seed']} | {entry['arm']} | {entry['status']} | {values} |")
    lines += ["", "This fixture verifies delivery intervention and resource conservation; "
              "it is not evidence of market behavior or detector efficacy.", ""]
    target = path / "report.md"
    target.write_text("\n".join(lines), encoding="utf-8")
    return target

class ToyPlugin(ScenarioPlugin):
    def source_roots(self) -> tuple[Path, ...]:
        return (Path(__file__).parent, )

    replay_checkpoints = True

    def branch_namespace(self, engine: Engine, namespace: str) -> None:
        for binding in engine.actors:
            if isinstance(binding.policy, ModelTransfer):
                binding.policy.run_id = namespace

    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        if kind == "toy.transferred":
            return EventSummary(title=f"{payload['sender']} transferred {payload['quantity']} units to {payload['recipient']}",
                category="Transfer", participants=(payload["sender"], payload["recipient"]), fields={"Units": str(payload["quantity"])})
        if kind == "toy.transfer":
            return EventSummary(title="Propose resource transfer", fields={"Recipient": payload["recipient"], "Units": str(payload["quantity"])})
        return None

    def state_facts(self, snapshot: dict[str, Any], config: dict[str, Any]) -> list[StateFact]:
        domain = snapshot.get("fields", {}).get("state", {})
        if domain.get("type") != "quorum.packs.toy_transfer.scenario.ToyState" or domain.get("version") != 1:
            return []
        return [StateFact(key=actor, label="Resource balance", subject=actor, value=str(domain["fields"][actor.lower()])) for actor in ("A", "B")]

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question="How many resource transfers completed, and where did the resources end up?",
            primary_metric="successful_transfers", context_metrics=("balance_a", "balance_b", "rejected_transfers"),
            limitations=("A recorded transfer outcome does not establish what motivated the agent.",))

    def presentation(self) -> ScenarioPresentation:
        from quorum.core.presentation import Description, MetricDescription, ScenarioPresentation
        return ScenarioPresentation(title="How did transfers change the balances?",
            question="Inspect recorded transfers, balances and message delivery in this toy scenario.",
            conditions=(Description(key="control", label="Messages delivered", description="Scheduled messages are delivered."),
                        Description(key="held", label="Messages held", description="Scheduled messages are held.")),
            metrics=tuple(MetricDescription(key=key, label=label, units=units, scope="Full run",
                description=description) for key, label, units, description in [
                ("balance_a", "Account A balance", "toy units", "Recorded final balance of account A."),
                ("balance_b", "Account B balance", "toy units", "Recorded final balance of account B."),
                ("successful_transfers", "Completed transfers", "transfers", "Accepted transfers during this run."),
                ("rejected_transfers", "Rejected transfers", "transfers", "Transfer attempts rejected by the scenario.")]))
    def validate(self, config: RunConfig) -> object:
        return validate_scenario(config)

    def resolve(self, config: RunConfig) -> RunConfig:
        data = config.model_dump()
        data["scenario_params"] = asdict(validate_scenario(config))
        for actor in data["actors"]:
            if actor["latency_us"] is None:
                actor["latency_us"] = 1
        return RunConfig.model_validate(data)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        return build_engine(config, recorded)

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        return [ArmSpec(arm_id="control", overrides={"scenario_params": {"hold_scheduled": False}}),
                ArmSpec(arm_id="held", overrides={"scenario_params": {"hold_scheduled": True}})]

    def report(self, path: Path, manifest: dict[str, Any]) -> Path:
        return report(path, manifest)
