import ast
import json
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
