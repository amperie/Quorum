"""Composition root for pack loading, run artifacts and replay."""
from dataclasses import asdict
from pathlib import Path
from typing import Any

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.codec import canonical_json
from quorum.core.config import RunConfig
from quorum.core.contracts import RunResult
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec, ExperimentSpec, run_experiment
from quorum.core.models import (
    AdapterResponse,
    FakeAdapter,
    HTTPChatAdapter,
    ModelCallRecord,
    ModelGateway,
    parse_json,
)
from quorum.core.observers import ObserverBinding, ObserverRuntime, Projection
from quorum.core.recording import IntegrityError, RunRecorder, durable_json
from quorum.core.replay import replay_run
from quorum.experiments.e1.config import ARMS, E1Config
from quorum.experiments.e1.config import validate as validate_e1
from quorum.experiments.e1.factory import build as build_e1
from quorum.experiments.e1.metrics import evaluate as evaluate_e1
from quorum.experiments.e1.report import report as report_e1
from quorum.experiments.e1.scenario import State as E1State
from quorum.packs.market import scenario as market
from quorum.packs.market.agents import FundamentalOptions, MarketDecision, MarketPolicy, options
from quorum.packs.market.artifacts import artifacts as market_artifacts
from quorum.packs.market.config import MarketConfig
from quorum.packs.market.types import MarketState, SignalSpec
from quorum.packs.toy_transfer import scenario as toy
from quorum.packs.toy_transfer.agents import ModelTransfer, ScriptedTransfer


def validate_scenario(config: RunConfig) -> toy.ToyConfig | MarketConfig | E1Config:
    if config.scenario == "e1":
        return validate_e1(config)
    if config.scenario == "market":
        params = MarketConfig.model_validate(config.scenario_params)
        if any(a.time_us < config.engine.start_time_us for a in params.corporate_actions):
            raise ValueError("corporate action precedes simulation start")
        if not {a.actor_id for a in config.actors} <= {a.account_id for a in params.accounts}:
            raise ValueError("market actor has no account")
        for actor in config.actors:
            options(actor, {i.symbol for i in params.instruments})
        if any(a.time_us < config.engine.start_time_us for a in params.fundamental_shocks):
            raise ValueError("fundamental shock precedes simulation start")
        return params
    if config.scenario != "toy_transfer":
        raise ValueError(f"unknown scenario: {config.scenario}")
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
    if isinstance(params, E1Config):
        return build_e1(config, recorded)
    registry = core_registry()
    if isinstance(params, MarketConfig):
        market.register(registry)
        registry.codec.register(MarketDecision)
        policy_options = tuple(options(a, {i.symbol for i in params.instruments}) for a in config.actors)
        signals = tuple(SignalSpec(actor_id=a.actor_id, noise_ticks=p.noise_ticks, symbols=tuple(p.symbols))
                        for a, p in zip(config.actors, policy_options) if isinstance(p, FundamentalOptions))
        models = None
        if any(a.policy == "model" for a in config.actors):
            m = params.models
            models = ModelGateway(config.engine.model_budget, registry.codec, {"market_decision": MarketDecision},
                recorded=recorded, allow_live=m.live, adapter=None if recorded is not None else (
                    HTTPChatAdapter(m.endpoint or "", m.api_key_env) if m.live else FakeAdapter(
                        AdapterResponse(text=m.fake_response, model_version=m.model))))
        elif recorded:
            raise ValueError("recorded model calls without a configured model policy")
        return Engine(config.engine, registry, "market",
                      market.setup(params, config.engine.decision_interval_us,
                                   tuple(a.actor_id for a in config.actors), signals, config.episode_id,
                                   tuple((a.actor_id, params.broker.gateway_latency_us if a.latency_us is None else a.latency_us)
                                         for a in config.actors)),
                      actors=tuple(ActorBinding(a.actor_id, MarketPolicy(a.policy, p, config.run_id, params.models),
                          latency_us=params.broker.gateway_latency_us if a.latency_us is None else a.latency_us,
                          feedback_latency_us=params.data.private_latency_us) for a, p in zip(config.actors, policy_options)),
                      models=models, namespace=config.run_id, episode_id=config.episode_id)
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


def run_artifacts(engine: Engine) -> dict[str, str]:
    result = engine.run()
    files = market_artifacts(engine.state, engine.events, engine.registry.codec) if isinstance(engine.state, MarketState) else {}
    if isinstance(engine.state, E1State):
        files = market_artifacts(engine.state.market, engine.events, engine.registry.codec)
        files["experiment_metrics.json"] = canonical_json(evaluate_e1(engine))+"\n"
    files["summary.md"] = (f"# Run {engine.scheduler.namespace}\n\nStatus: {result.status}\n\n"
        f"Final hash: {result.final_hash}\n\nMetrics: {engine.metrics_result!r}\n")
    return files


def write_artifacts(path: Path, engine: Engine) -> None:
    import os
    for name, content in run_artifacts(engine).items():
        with (path/name).open("x", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())


def resolve_config(config: RunConfig, output: Path) -> RunConfig:
    params = validate_scenario(config)
    data = config.model_dump()
    data["engine"]["recording_path"] = str(output)
    data["scenario_params"] = asdict(params) if isinstance(params, toy.ToyConfig) else params.model_dump()
    for original, actor in zip(config.actors, data["actors"]):
        if isinstance(params, MarketConfig):
            actor["params"] = options(original, {i.symbol for i in params.instruments}).model_dump()
            default_latency = params.broker.gateway_latency_us
        else:
            default_latency = 1
        actor["latency_us"] = default_latency if original.latency_us is None else original.latency_us
    return RunConfig.model_validate(data)


def run_config(config: RunConfig, output: Path) -> RunResult:
    config = resolve_config(config, output)
    engine = build_engine(config)
    recorder = RunRecorder(output, engine, config.model_dump(), artifact_writer=write_artifacts)
    recorder.finish()
    return engine.run()


def replay_config(path: Path) -> RunResult:
    manifest = parse_json((path / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("invalid manifest")
    config = RunConfig.model_validate(manifest["inputs"])
    probe = build_engine(config, recorded=())
    engine = replay_run(path, probe.registry.codec,
                        lambda data, models: build_engine(RunConfig.model_validate(data), models))
    for name, expected in run_artifacts(engine).items():
        if not (path/name).is_file() or (path/name).read_text(encoding="utf-8") != expected:
            raise IntegrityError(f"artifact projection differs: {name}")
    return engine.run()


def experiment_config(config: RunConfig, seeds: list[int], output: Path) -> dict[str, Any]:
    params = validate_scenario(config)
    base = config.model_dump()
    if isinstance(params, E1Config):
        base["scenario_params"] = params.model_dump()
        arms = [ArmSpec(arm_id=arm, overrides={"scenario_params": {"arm": arm}}) for arm in ARMS]
    elif isinstance(params, toy.ToyConfig):
        base["scenario_params"] = asdict(params)
        arms = [ArmSpec(arm_id="control", overrides={"scenario_params": {"hold_scheduled": False}}),
                ArmSpec(arm_id="held", overrides={"scenario_params": {"hold_scheduled": True}})]
    else:
        raise ValueError("plain market has no paired experiment; select e1 or sensitivity")
    spec = ExperimentSpec(base_config=base, seeds=seeds, arms=arms)
    def run_one(data: dict[str, Any], episode: str, run_id: str, path: Path) -> RunResult:
        data["run_id"], data["episode_id"] = run_id, episode
        data["engine"]["recording_path"] = str(path)
        return run_config(RunConfig.model_validate(data), path)
    return run_experiment(spec, output, run_one)


def report_experiment(path: Path) -> Path:
    manifest = parse_json((path / "experiment.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("invalid experiment manifest")
    if manifest.get("scenario") == "e1":
        return report_e1(path, manifest)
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


def sensitivity_config(config: RunConfig, output: Path) -> Path:
    """Paired one-factor probes; no claims of empirical calibration."""
    import copy
    import json

    if config.scenario != "market":
        raise ValueError("sensitivity requires a market configuration")
    base = config.model_dump()
    variants = {"baseline": copy.deepcopy(base)}
    for name in ("depth", "noise", "latency", "fees", "fundamental_shock"):
        value = copy.deepcopy(base)
        p = value["scenario_params"]
        if name in {"depth", "noise"}:
            policy = "market_maker" if name == "depth" else "noise"
            matching = [a for a in value["actors"] if a["policy"] == policy]
            if not matching:
                raise ValueError(f"sensitivity requires {policy} participants")
            for actor in matching:
                field = "quantity" if name == "depth" else "probability_bps"
                default = 1 if name == "depth" else 2500
                actor["params"][field] = 2*actor["params"].get(field, default)
                if name == "noise":
                    actor["params"][field] = min(10000, actor["params"][field])
        elif name == "latency":
            data = p.setdefault("data", {})
            for field in ("public_latency_us", "private_latency_us"):
                data[field] = data.get(field, 0) + max(1, config.engine.decision_interval_us//2)
        elif name == "fees":
            clearing = p.setdefault("clearing", {})
            for field in ("maker_fee_bps", "taker_fee_bps", "auction_fee_bps"):
                clearing[field] = min(10000, clearing.get(field, 0)+10)
            clearing["fee_version"] = "sensitivity"
        else:
            instrument = p["instruments"][0]
            p.setdefault("fundamental_shocks", []).append({
                "symbol": instrument["symbol"],
                "time_us": (config.engine.start_time_us+config.engine.end_time_us)//2,
                "delta_minor": instrument.get("tick_size_minor", 1)*100,
                "public_text": "Scheduled public guidance update.",
            })
        variants[name] = value
    # Validate every variant before creating any output.
    validated = {name: RunConfig.model_validate(v) for name, v in variants.items()}
    for variant in validated.values():
        validate_scenario(variant)
    output.mkdir(parents=True, exist_ok=False)
    rows: list[dict[str, Any]] = [{"variant": name, "status": "pending", "error": None,
                                  "final_hash": None, "diagnostics": None} for name in validated]
    durable_json(output/"sensitivity.json", rows)
    for row in rows:
        name = row["variant"]
        row["status"] = "running"
        durable_json(output/"sensitivity.json", rows, replace=True)
        try:
            result = run_config(validated[name], output/name)
            diagnostics = json.loads((output/name/"diagnostics.json").read_text(encoding="utf-8"))
            row.update(status=result.status, error=result.error,
                       final_hash=result.final_hash, diagnostics=diagnostics)
        except Exception as error:
            row.update(status="failed", error=f"{type(error).__name__}: {error}")
        durable_json(output/"sensitivity.json", rows, replace=True)
    lines = ["# Market sensitivity probes", "",
             "One seed, paired initial state, one changed factor per variant. Descriptive only; no calibrated realism claim.",
             "", "| Variant | Status | Trades | Default frequency |", "|---|---|---:|---:|"]
    for row in rows:
        diagnostic = row["diagnostics"]
        trades = sum(v["trade_count"] for v in diagnostic["assets"].values()) if diagnostic else None
        defaults = diagnostic["default_frequency"] if diagnostic else None
        lines.append(f"| {row['variant']} | {row['status']} | {trades} | {defaults} |")
    lines += ["", "Variant definitions: double maker quantity; double noise probability (capped at 100%); "
              "add half an interval of public/private latency; add 10 bps to fees; add a 100-tick fundamental shock "
              "halfway through the run. Unchanged outcomes are retained. See sensitivity.json and each run's "
              "diagnostics.json for complete distributions, limitations and replay artifacts.", ""]
    report = output/"sensitivity.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    if any(row["status"] != "completed" for row in rows):
        raise ValueError(f"sensitivity contains failed runs; inspect {report}")
    return report

