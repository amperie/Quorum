import ast
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from quorum import config_cli
from quorum.cli import main
from quorum.core.extensions import ScenarioPlugin
from quorum.storage import create_backend, load_config


@pytest.fixture
def configured(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    settings = yaml.safe_load((root / "config.yaml").read_text())
    settings["storage"]["file"]["root"] = str(tmp_path / "store")
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(settings))
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "toy.yaml").write_text((root / "configs/toy.yaml").read_text())
    (profiles / "market.yaml").write_text((root / "configs/market/market_cash_single.yaml").read_text())
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("profile", ["toy", "market"])
def test_q_records_different_packs_and_replays(configured, capsys, profile):
    assert main(["execute", f"profiles/{profile}.yaml"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "completed"
    assert main(["store", "replay", "--run", result["run_id"]]) == 0
    assert json.loads(capsys.readouterr().out)["replay_verified"]


def test_q_framework_experiment_uses_relative_base_and_reports(configured, capsys):
    path = configured / "profiles/experiment.yaml"
    path.write_text("workflow: experiment\nbase_config: toy.yaml\nseeds: [0, 1]\n")
    assert config_cli.main([str(path), "--live"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "completed"
    assert len(result["runs"]) == 4
    with create_backend(load_config(configured / "config.yaml")) as store:
        assert all(store.get_run(row["run_id"])["status"] == "completed" for row in result["runs"])


@pytest.mark.parametrize("experiment", [False, True])
def test_serial_workflows_never_import_ray(configured, experiment):
    path = configured / "profiles/toy.yaml"
    if experiment:
        path = configured / "profiles/experiment.yaml"
        path.write_text("workflow: experiment\nbase_config: toy.yaml\nseeds: [1]\n")
    script = """
import sys
from importlib.abc import MetaPathFinder

class NoRay(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'ray' or fullname.startswith('ray.'):
            raise AssertionError('Serial execution attempted to import Ray')

sys.meta_path.insert(0, NoRay())
from quorum.config_cli import main
from quorum.services import ray_execution, ray_runs, run_worker
assert main([sys.argv[1]]) == 0
assert not any(name == 'ray' or name.startswith('ray.') for name in sys.modules)
"""
    completed = subprocess.run([sys.executable, "-c", script, str(path)],
                               capture_output=True, text=True, timeout=60)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert json.loads(completed.stdout)["status"] == "completed"


def test_q_custom_workflow_dispatch_is_not_pack_specific(configured, monkeypatch):
    path = configured / "profiles/custom.yaml"
    path.write_text("base_config: toy.yaml\ncustom_setting: 7\n")
    calls = []
    plugin = SimpleNamespace(validate=lambda config: calls.append(config.scenario),
        run_study=lambda path, live: calls.append((path, live)) or 1)
    monkeypatch.setattr(config_cli, "load_plugin", lambda name: plugin)
    monkeypatch.setattr(config_cli, "create_backend", lambda _: pytest.fail("Custom hook owns storage"))
    assert config_cli.main([str(path), "--live"]) == 1
    assert calls == ["toy_transfer", (path, True)]


@pytest.mark.parametrize("data", [
    "[]", "scenario: toy_transfer\nscenario: other\n", "base_config: []\n",
    "workflow: experiment\nbase_config: toy.yaml\nseeds: [0, 0]\n",
    "workflow: experiment\nbase_config: toy.yaml\nseeds: [-1]\n",
    "workflow: experiment\nbase_config: toy.yaml\nseeds: [0]\nunknown: 1\n",
    "workflow: typo\nbase_config: toy.yaml\nseeds: [0]\n",
    "base_config: toy.yaml\ncustom_setting: 1\n",
])
def test_invalid_or_unsupported_workflow_never_opens_storage(configured, monkeypatch, capsys, data):
    path = configured / "profiles/bad.yaml"
    path.write_text(data)
    monkeypatch.setattr(config_cli, "create_backend", lambda _: pytest.fail("Invalid config opened storage"))
    assert config_cli.main([str(path)]) == 2
    assert "Configured workflow failed:" in capsys.readouterr().err


def test_q_has_no_domain_imports_and_study_hook_is_optional():
    tree = ast.parse(Path(config_cli.__file__).read_text())
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        assert not any(n.startswith(("quorum.packs", "quorum.experiments")) for n in names)
    assert "run_study" not in ScenarioPlugin.__abstractmethods__


def test_q_reports_selected_postgres_backend_and_chained_failure(configured, monkeypatch, capsys):
    from quorum.storage.errors import Unavailable

    deployed = configured / "data/deployment.yaml"
    deployed.parent.mkdir()
    settings = yaml.safe_load((configured / "config.yaml").read_text())
    settings["storage"]["backend"] = "postgres_minio"
    deployed.write_text(yaml.safe_dump(settings))

    def fail(config):
        assert config.backend == "postgres_minio"
        try:
            raise RuntimeError("database statement timed out")
        except RuntimeError as exc:
            raise Unavailable("PostgreSQL transaction failed") from exc

    monkeypatch.setattr(config_cli, "create_backend", fail)
    assert config_cli.main(["profiles/toy.yaml"]) == 2
    output = capsys.readouterr()
    assert not output.out
    assert "backend=postgres_minio" in output.err
    assert str(deployed) in output.err
    assert "Traceback (most recent call last)" in output.err
    assert "RuntimeError: database statement timed out" in output.err
    assert "Unavailable: PostgreSQL transaction failed" in output.err


def test_q_logs_individual_run_failure(configured, monkeypatch, capsys):
    from quorum.storage.errors import Unavailable

    path = configured / "profiles/experiment.yaml"
    path.write_text("workflow: experiment\nbase_config: toy.yaml\nseeds: [42]\n")

    def fail(*args, **kwargs):
        raise Unavailable("Object publication unavailable")

    monkeypatch.setattr(config_cli.EngineRuns, "execute", fail)
    assert config_cli.main([str(path)]) == 1
    output = capsys.readouterr()
    assert "seed=42" in output.err
    assert "Traceback (most recent call last)" in output.err
    assert "Unavailable: Object publication unavailable" in output.err
    assert json.loads(output.out)["status"] == "failed"


@pytest.mark.parametrize("argv", [[], ["-h"], ["--help"]])
def test_q_help_without_config_or_storage(monkeypatch, capsys, argv):
    monkeypatch.setattr(config_cli, "create_backend", lambda _: pytest.fail("Help opened storage"))
    if argv:
        with pytest.raises(SystemExit) as exc:
            config_cli.main(argv)
        assert exc.value.code == 0
    else:
        assert config_cli.main(argv) == 0
    output = capsys.readouterr()
    assert not output.err
    for text in ("usage: q", "--ray-workers", "--live", "Workflows:", "Storage:", "Examples:"):
        assert text in output.out


@pytest.mark.parametrize("workers", ["0", "-1", "257", "1.5", "abc"])
def test_q_rejects_invalid_workers_before_loading_config(workers, capsys):
    with pytest.raises(SystemExit) as exc:
        config_cli.main(["missing.yaml", "--ray-workers", workers])
    assert exc.value.code == 2
    assert "--ray-workers" in capsys.readouterr().err


@pytest.mark.parametrize("experiment", [False, True])
@pytest.mark.parametrize("backend", ["serial", "ray"])
def test_q_ray_workers_overrides_execution(configured, monkeypatch, experiment, backend):
    from quorum.services import ray_runs

    path = configured / "profiles/toy.yaml"
    data = yaml.safe_load(path.read_text())
    if experiment:
        path = configured / "profiles/experiment.yaml"
        data = {"workflow": "experiment", "base_config": "toy.yaml", "seeds": [42, 43]}
    data["execution"] = {"backend": backend, "max_parallel_runs": 2, "cpus_per_run": 2}
    if backend == "ray":
        data["execution"].update(mode="remote", address="ray://example:10001")
    path.write_text(yaml.safe_dump(data))
    calls = []

    def execute(storage, config, execution):
        calls.append(execution)
        return {"status": "completed"}

    def execute_experiment(self, config, seeds, execution, **kwargs):
        assert seeds == [42, 43]
        return execute(self.storage, config, execution)

    monkeypatch.setattr(ray_runs, "execute_run", execute)
    monkeypatch.setattr(config_cli.EngineExperiments, "execute", execute_experiment)
    assert config_cli.main([str(path), "--ray-workers", "10"]) == 0
    assert len(calls) == 1
    execution = calls[0]
    assert (execution.backend, execution.mode, execution.address) == ("ray", "local", None)
    assert execution.max_parallel_runs == 10
    assert execution.cpus_per_run == 2


def test_q_custom_study_rejects_ray_override(configured, monkeypatch, capsys):
    path = configured / "profiles/custom.yaml"
    path.write_text("base_config: toy.yaml\n")
    plugin = SimpleNamespace(validate=lambda config: None,
        run_study=lambda *a, **kw: pytest.fail("Unsupported override dispatched custom study"))
    monkeypatch.setattr(config_cli, "load_plugin", lambda name: plugin)
    with pytest.raises(SystemExit) as exc:
        config_cli.main([str(path), "--ray-workers", "2"])
    assert exc.value.code == 2
    assert "custom studies" in capsys.readouterr().err



@pytest.mark.parametrize("path", ["configs/toy.yaml", "configs/toy.YML", "configs/toy.json"])
def test_quorum_config_alias_preserves_runner_arguments(monkeypatch, path):
    calls = []
    def run(args):
        calls.append(args)
        return 7
    monkeypatch.setattr(config_cli, "main", run)
    args = [path, "--live", "--ray-workers", "2"]
    assert main(args) == 7
    assert calls == [args]
