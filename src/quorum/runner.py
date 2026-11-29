"""Domain-independent orchestration through installed scenario interfaces."""
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from quorum.core.config import RunConfig
from quorum.core.contracts import RunResult
from quorum.core.engine import Engine
from quorum.core.experiments import ExperimentSpec, run_experiment
from quorum.core.extensions import ScenarioPlugin, load_plugin
from quorum.core.models import ModelCallRecord, parse_json
from quorum.core.recording import IntegrityError, RunRecorder
from quorum.core.replay import replay_run


def validate_scenario(config: RunConfig) -> object:
    return load_plugin(config.scenario).validate(config)


def build_engine(config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
    plugin = load_plugin(config.scenario)
    plugin.validate(config)
    engine = plugin.build(config, recorded)
    if not isinstance(engine, Engine):
        raise TypeError("scenario plugin must build an Engine")
    engine.registry.codec.dumps(engine.snapshot())
    engine.implementation = plugin.provenance()
    if type(plugin).round_metrics is not ScenarioPlugin.round_metrics:
        engine.round_metrics = lambda state, views, time_us, index: plugin.round_metrics(state, views, time_us, index, deepcopy(config))
    return engine


def run_artifacts(engine: Engine) -> dict[str, str]:
    result = engine.run()
    exporter = engine.registry.scenarios[engine.scenario_name].artifacts
    files = dict(exporter.artifacts(engine)) if exporter is not None else {}
    reserved = {"summary.md", "manifest.json", "resolved_config.json", "commits.jsonl",
                "events.jsonl", "model_calls.jsonl", "metrics.json", "result.json", "initial_state.json",
                "final_state.json", "manifest.initial.json", "manifest.final.json", "timing.json",
                "recording.raw.jsonl"}
    seen: set[str] = set()
    devices = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)}
    for name, content in files.items():
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name)
                or name.casefold() in reserved | seen
                or name.split(".")[0].casefold() in devices
                or name.endswith((".", " "))
                or not isinstance(content, str)):
            raise ValueError(f"invalid or reserved artifact name/content: {name!r}")
        seen.add(name.casefold())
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
    plugin = load_plugin(config.scenario)
    plugin.validate(config)
    resolved = plugin.resolve(config)
    if not isinstance(resolved, RunConfig) or resolved.scenario != config.scenario:
        raise ValueError("plugin resolution must preserve scenario identity")
    data = resolved.model_dump()
    data["engine"]["recording_path"] = str(output)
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
    config = resolve_config(config, output)
    base = config.model_dump()
    arms = load_plugin(config.scenario).arms(config)
    spec = ExperimentSpec(base_config=base, seeds=seeds, arms=arms)
    def run_one(data: dict[str, Any], episode: str, run_id: str, path: Path) -> RunResult:
        data["run_id"], data["episode_id"] = run_id, episode
        data["engine"]["recording_path"] = str(path)
        return run_config(RunConfig.model_validate(data), path)
    return run_experiment(spec, output, run_one)


def report_experiment(path: Path) -> Path:
    manifest = parse_json((path / "experiment.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("scenario"), str):
        raise ValueError("invalid experiment manifest")
    return load_plugin(manifest["scenario"]).report(path, manifest)


def analysis_config(config: RunConfig, name: str, output: Path) -> Path:
    plugin = load_plugin(config.scenario)
    plugin.validate(config)
    return plugin.analyze(name, config, output, run_config)


def sensitivity_config(config: RunConfig, output: Path) -> Path:
    """Compatibility alias for the named analysis capability."""
    return analysis_config(config, "sensitivity", output)
