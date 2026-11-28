"""Exercise an installed-style external provider without patching runner dispatch."""
import ast
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from quorum.core.config import ActorConfig, EngineConfig, RunConfig
from quorum.core.extensions import load_plugin
from quorum.core.recording import IntegrityError
from quorum.runner import (
    analysis_config,
    build_engine,
    experiment_config,
    replay_config,
    report_experiment,
    resolve_config,
    run_artifacts,
    run_config,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def external(tmp_path, monkeypatch):
    source = tmp_path / "site"
    shutil.copytree(ROOT / "examples/counter-pack/src/quorum_counter", source / "quorum_counter")
    metadata = source / "quorum_counter_example-0.1.0.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Metadata-Version: 2.1\nName: quorum-counter-example\nVersion: 0.1.0\n")
    (metadata / "entry_points.txt").write_text(
        "[quorum.scenarios]\ncounter = quorum_counter:CounterPlugin\ncounter_full = quorum_counter:FullCounterPlugin\n")
    monkeypatch.syspath_prepend(str(source))
    sys.modules.pop("quorum_counter", None)
    importlib.invalidate_caches()
    yield source
    sys.modules.pop("quorum_counter", None)


def config(**params):
    return RunConfig(scenario="counter_full", engine=EngineConfig(end_time_us=10),
                     scenario_params=params, actors=[])


def test_external_pack_run_replay_and_custom_scheduler(external, tmp_path):
    cfg = config(steps=3, increment=2, custom_scheduler=True)
    output = tmp_path / "run"
    result = run_config(cfg, output)
    assert result.status == "completed"
    assert (output / "counter.txt").read_text() == "6\n"
    assert replay_config(output) == result
    engine = build_engine(cfg)
    before = engine.scheduler.snapshot()
    fork = engine.scheduler.fork()
    assert type(fork) is type(engine.scheduler)
    fork.pop()
    assert engine.scheduler.snapshot() == before
    assert fork.snapshot().history == (0,)
    engine.run()
    assert engine.scheduler.snapshot().history == (0, 1, 2)
    # The serialized snapshot includes custom state, affecting the hash.
    first_hash = engine.registry.codec.digest(engine.snapshot())
    engine.scheduler.history.append(99)
    assert engine.registry.codec.digest(engine.snapshot()) != first_hash


def test_custom_scheduler_rollback(external):
    engine = build_engine(config(custom_scheduler=True))
    before = engine.snapshot()
    def fail(*args):
        raise ValueError("transition failed")
    engine.scenario.transition = fail
    with pytest.raises(ValueError, match="transition failed"):
        engine.step()
    assert engine.snapshot() == before
    assert engine.scheduler.history == []


def test_optional_capabilities_and_defaults(external, tmp_path):
    cfg = config().model_copy(update={"scenario": "counter"})
    engine = build_engine(cfg)
    assert type(engine.scheduler).__name__ == "Scheduler"
    assert engine.actors == () and engine.models is None
    assert engine.observers.bindings == {} and engine.observers.projections == {}
    assert set(run_artifacts(engine)) == {"summary.md"}
    plugin = load_plugin("counter")
    with pytest.raises(ValueError, match="experiment arms"):
        experiment_config(cfg, [0], tmp_path / "experiment")
    with pytest.raises(ValueError, match="experiment report"):
        plugin.report(tmp_path, {})
    with pytest.raises(ValueError, match="analysis"):
        analysis_config(cfg, "single", tmp_path / "analysis")
    assert not (tmp_path / "experiment").exists()
    assert not (tmp_path / "analysis").exists()
    with pytest.raises(ValueError):
        ActorConfig(actor_id="no-policy")
    assert EngineConfig().recording_path == "runs/run"


def test_external_optional_experiment_report_analysis(external, tmp_path):
    output = tmp_path / "experiment"
    manifest = experiment_config(config(), [0, 1], output)
    assert manifest["status"] == "completed" and len(manifest["runs"]) == 4
    for seed in [0, 1]:
        for arm, expected in [("one", 3), ("two", 6)]:
            run = output / f"seed{seed}" / arm
            assert int((run / "counter.txt").read_text()) == expected
            assert replay_config(run).status == "completed"
    assert "completed" in report_experiment(output).read_text()
    assert analysis_config(config(), "single", tmp_path / "analysis").read_text() == "3\n"


@pytest.mark.parametrize("params", [{"steps": -1}, {"steps": True}, {"steps": 11}, {"unknown": 1}])
def test_external_invalid_input_creates_no_output(external, tmp_path, params):
    output = tmp_path / "invalid"
    with pytest.raises(ValueError):
        run_config(config(**params), output)
    assert not output.exists()


def test_external_zero_steps_boundary(external, tmp_path):
    output = tmp_path / "zero"
    result = run_config(config(steps=0), output)
    assert result.processed_events == 0
    assert (output / "counter.txt").read_text() == "0\n"
    assert replay_config(output) == result


def test_external_source_changes_block_replay(external, tmp_path):
    output = tmp_path / "source"
    run_config(config(), output)
    source = external / "quorum_counter/__init__.py"
    source.write_text(source.read_text() + "\n# changed implementation\n")
    with pytest.raises(IntegrityError, match="extension implementation"):
        replay_config(output)


def test_missing_provenance_blocks_external_replay(external, tmp_path):
    output = tmp_path / "missing"
    run_config(config(), output)
    path = output / "manifest.json"
    manifest = json.loads(path.read_text())
    del manifest["implementation"]
    path.write_text(json.dumps(manifest))
    with pytest.raises(IntegrityError, match="extension implementation"):
        replay_config(output)


@pytest.mark.parametrize("name", ["../outside", "C:escape", "a/b", "a\\b", "..", "manifest.json", "summary.md", "MANIFEST.JSON", "trailing.", "trailing ", "NUL.txt", "COM1", "bad?file",
                                "final_state.json", "FINAL_STATE.JSON", "manifest.initial.json",
                                "manifest.final.json", "timing.json", "recording.raw.jsonl"])
def test_artifact_names_cannot_escape_or_replace_framework_files(external, name):
    engine = build_engine(config())
    exporter = engine.registry.scenarios[engine.scenario_name].artifacts
    exporter.artifacts = lambda _: {name: "invalid"}
    with pytest.raises(ValueError, match="artifact"):
        run_artifacts(engine)


def test_duplicate_unknown_and_wrong_class_providers(external):
    with pytest.raises(ValueError, match="unknown scenario"):
        load_plugin("no-such-pack")
    metadata = external / "bad-1.0.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Metadata-Version: 2.1\nName: bad\nVersion: 1.0\n")
    entry = metadata / "entry_points.txt"
    entry.write_text("[quorum.scenarios]\ncounter = quorum_counter:CounterPlugin\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_plugin("counter")
    entry.write_text("[quorum.scenarios]\nwrong = quorum_counter:State\n")
    with pytest.raises(TypeError, match="ScenarioPlugin subclass"):
        load_plugin("wrong")


def test_external_cli_discovery_in_fresh_process(external, tmp_path):
    cfg = tmp_path / "config.json"
    cfg.write_text(config(custom_scheduler=True).model_dump_json())
    output = tmp_path / "cli"
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(external), str(ROOT / "src")])}
    for args in [
        ["validate", "--config", str(cfg), "--output", str(output)],
        ["run", "--config", str(cfg), "--output", str(output)],
        ["replay", "--run", str(output)],
        ["analyze", "--analysis", "single", "--config", str(cfg), "--output", str(tmp_path / "analysis")],
    ]:
        result = subprocess.run([sys.executable, "-m", "quorum", *args], env=env,
                                capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
    assert (output / "counter.txt").read_text() == "3\n"


def test_framework_has_no_domain_imports():
    paths = list((ROOT / "src/quorum/core").glob("*.py"))
    paths += [ROOT / "src/quorum" / f for f in ["runner.py", "cli.py", "config_cli.py", "live_cli.py", "bootstrap.py"]]
    for path in paths:
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
                [a.name for a in node.names] if isinstance(node, ast.Import) else [])
            assert all(not n.startswith(("quorum.packs", "quorum.experiments")) for n in names), path


def test_framework_q_runs_installed_external_pack(external, tmp_path, monkeypatch, capsys):
    import yaml

    from quorum.cli import main
    settings = yaml.safe_load((ROOT / "config.yaml").read_text())
    settings["storage"]["file"]["root"] = str(tmp_path / "store")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(settings))
    (tmp_path / "run.yaml").write_text(yaml.safe_dump(config(steps=3, increment=2).model_dump()))
    monkeypatch.chdir(tmp_path)
    assert main(["execute", "run.yaml"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "completed"
    assert main(["store", "replay", "--run", result["run_id"]]) == 0
    assert json.loads(capsys.readouterr().out)["replay_verified"]


def test_resolution_persists_pack_defaults(external, tmp_path):
    resolved = resolve_config(config(), tmp_path)
    assert resolved.scenario_params == {"steps": 3, "increment": 1, "custom_scheduler": False}
    assert resolved.engine.recording_path == str(tmp_path)


def test_bad_scheduler_fork_does_not_mutate_committed_queue(external):
    engine = build_engine(config(custom_scheduler=True))
    engine.scheduler.fork = lambda: engine.scheduler
    before = engine.snapshot()
    with pytest.raises(ValueError, match="independent queue"):
        engine.step()
    assert engine.snapshot() == before


def test_custom_scheduler_must_start_fresh(external):
    from quorum_counter import CountingScheduler, Setup

    from quorum.core.engine import Engine
    built = build_engine(config())
    scheduler = CountingScheduler(built.config, "wrong-namespace")
    with pytest.raises(ValueError, match="fresh"):
        Engine(built.config, built.registry, "counter_full", Setup(steps=1, increment=1),
               scheduler=scheduler)


def test_broken_entry_point_has_actionable_error(external):
    entry = external / "quorum_counter_example-0.1.0.dist-info/entry_points.txt"
    entry.write_text("[quorum.scenarios]\nbroken = absent_extension:Plugin\n")
    with pytest.raises(ValueError, match="cannot load scenario extension"):
        load_plugin("broken")


def test_case_colliding_artifacts_rejected_before_writes(external, tmp_path):
    from quorum.runner import write_artifacts
    engine = build_engine(config())
    exporter = engine.registry.scenarios[engine.scenario_name].artifacts
    exporter.artifacts = lambda _: {"same.txt": "one", "SAME.txt": "two"}
    with pytest.raises(ValueError, match="artifact"):
        write_artifacts(tmp_path, engine)
    assert list(tmp_path.iterdir()) == [external]


def test_unregistered_custom_snapshot_rejected_before_recording(external, tmp_path, monkeypatch):
    from dataclasses import dataclass

    from quorum_counter import CountingScheduler

    from quorum.core.scheduler import SchedulerSnapshot
    @dataclass(frozen=True, kw_only=True)
    class UnknownSnapshot(SchedulerSnapshot):
        extra: int = 1
    from dataclasses import fields
    original = CountingScheduler.snapshot
    def snapshot(self):
        base = original(self)
        return UnknownSnapshot(**{f.name: getattr(base, f.name) for f in fields(SchedulerSnapshot)})
    monkeypatch.setattr(CountingScheduler, "snapshot", snapshot)
    output = tmp_path / "invalid-snapshot"
    with pytest.raises(ValueError, match="registered"):
        run_config(config(custom_scheduler=True), output)
    assert not output.exists()
