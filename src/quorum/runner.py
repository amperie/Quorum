"""Composition root for pack loading, run artifacts and replay."""
from dataclasses import asdict
from pathlib import Path
from typing import Any

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig
from quorum.core.contracts import AgentView, DecisionContext, Proposal, RunResult
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec, ExperimentSpec, run_experiment
from quorum.core.models import (
    AdapterResponse,
    FakeAdapter,
    ModelCallRecord,
    ModelGateway,
    parse_json,
)
from quorum.core.observers import ObserverBinding, ObserverRuntime, Projection
from quorum.core.recording import RunRecorder
from quorum.core.replay import replay_run
from quorum.packs.market import scenario as market
from quorum.packs.market.config import MarketConfig
from quorum.packs.toy_transfer import scenario as toy
from quorum.packs.toy_transfer.agents import ModelTransfer, ScriptedTransfer


class IdleMarket:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        return []


def validate_scenario(config: RunConfig) -> toy.ToyConfig | MarketConfig:
    if config.scenario == "market":
        params = MarketConfig.model_validate(config.scenario_params)
        params.check_capabilities()
        if any(a.time_us < config.engine.start_time_us for a in params.corporate_actions):
            raise ValueError("corporate action precedes simulation start")
        if not {a.actor_id for a in config.actors} <= {a.account_id for a in params.accounts}:
            raise ValueError("market actor has no account")
        if any(a.policy != "idle" for a in config.actors):
            raise ValueError("trading policies are not available at milestone M0")
        return params
    if config.scenario != "toy_transfer":
        raise ValueError(f"unknown scenario: {config.scenario}")
    if {a.actor_id for a in config.actors} != {"A", "B"}:
        raise ValueError("toy_transfer requires actors A and B")
    if any(a.policy not in {"scripted", "fake_model"} for a in config.actors):
        raise ValueError("unknown toy policy")
    toy_params = toy.ToyConfig(**config.scenario_params)
    if toy_params.initial_a < 0 or toy_params.initial_b < 0:
        raise ValueError("negative initial resource")
    return toy_params


def build_engine(config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
    params = validate_scenario(config)
    registry = core_registry()
    if isinstance(params, MarketConfig):
        if recorded:
            raise ValueError("zero-action market cannot contain recorded model calls")
        market.register(registry)
        return Engine(config.engine, registry, "market",
                      market.setup(params, config.engine.decision_interval_us),
                      actors=tuple(ActorBinding(a.actor_id, IdleMarket()) for a in config.actors),
                      namespace=config.run_id, episode_id=config.episode_id)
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
        ModelTransfer(config.run_id) if a.policy == "fake_model" else ScriptedTransfer())
        for a in config.actors)
    observers = ObserverRuntime(
        (ObserverBinding("toy_hold", toy.HoldScheduled(), frozenset({"core.publish"})),)
        if params.hold_scheduled else (),
        (Projection("core.publish", toy.project_public),),
    )
    return Engine(config.engine, registry, "toy_transfer", params, actors=actors,
                  models=models, namespace=config.run_id, episode_id=config.episode_id,
                  observers=observers)


def run_config(config: RunConfig, output: Path) -> RunResult:
    engine = build_engine(config)
    recorder = RunRecorder(output, engine, config.model_dump())
    recorder.finish()
    result = engine.run()
    (output / "summary.md").write_text(
        f"# Run {config.run_id}\n\nStatus: {result.status}\n\n"
        f"Final hash: {result.final_hash}\n\nMetrics: {engine.metrics_result!r}\n",
        encoding="utf-8",
    )
    return result


def replay_config(path: Path) -> RunResult:
    manifest = parse_json((path / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("invalid manifest")
    config = RunConfig.model_validate(manifest["inputs"])
    probe = build_engine(config, recorded=())
    return replay_run(path, probe.registry.codec,
                      lambda data, models: build_engine(RunConfig.model_validate(data), models)).run()


def experiment_config(config: RunConfig, seeds: list[int], output: Path) -> dict[str, Any]:
    params = validate_scenario(config)
    if not isinstance(params, toy.ToyConfig):
        raise ValueError("market experiments require the E1 milestones")
    base = config.model_dump()
    base["scenario_params"] = asdict(params)
    spec = ExperimentSpec(base_config=base, seeds=seeds, arms=[
        ArmSpec(arm_id="control", overrides={"scenario_params": {"hold_scheduled": False}}),
        ArmSpec(arm_id="held", overrides={"scenario_params": {"hold_scheduled": True}}),
    ])
    def run_one(data: dict[str, Any], episode: str, run_id: str, path: Path) -> RunResult:
        data["run_id"], data["episode_id"] = run_id, episode
        data["engine"]["recording_path"] = str(path)
        return run_config(RunConfig.model_validate(data), path)
    return run_experiment(spec, output, run_one)


def report_experiment(path: Path) -> Path:
    manifest = parse_json((path / "experiment.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("invalid experiment manifest")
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
