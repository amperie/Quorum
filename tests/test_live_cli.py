import shutil
from pathlib import Path

import pytest
import yaml

from quorum.cli import main
from quorum.experiments.e1 import live
from quorum.storage.config import default_config_path


def test_deployment_default_does_not_silently_fall_back(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert default_config_path() == Path("config.yaml")
    (tmp_path / "data").mkdir()
    deployed = tmp_path / "data/deployment.yaml"
    deployed.write_text("invalid: [")
    assert default_config_path() == Path("data/deployment.yaml")
    from quorum.storage import load_config
    with pytest.raises(Exception):
        load_config(default_config_path())


def test_live_command_loads_env_and_runs_full_study_with_deployment(tmp_path, monkeypatch):
    shutil.copytree("configs", tmp_path / "configs")
    raw = yaml.safe_load(Path("config.yaml").read_text())
    raw["storage"]["file"]["root"] = str(tmp_path / "store")
    (tmp_path / "data").mkdir()
    (tmp_path / "data/deployment.yaml").write_text(yaml.safe_dump(raw))
    # A bad fallback makes selecting config.yaml observable.
    (tmp_path / "config.yaml").write_text("invalid: [")
    (tmp_path / ".env").write_text("AWS_PROFILE=server-profile\nOPENROUTER_API_KEY='literal${SECRET}'\n")
    # Register undo even when these keys were originally absent: dotenv writes
    # directly to the environment rather than through monkeypatch.
    monkeypatch.setenv("AWS_PROFILE", "")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    captured = []

    def execute(pilot):
        import os
        captured.append(pilot.plan)
        assert os.environ["AWS_PROFILE"] == "server-profile"
        assert os.environ["OPENROUTER_API_KEY"] == "literal${SECRET}"
        assert pilot.study.model.aws_profile is None
        assert pilot.storage.config.file.root == tmp_path / "store"
        return {"validation_status": "passed"}

    monkeypatch.setattr(live.LivePilot, "execute", execute)
    assert main(["live", "configs/e1/e1_bedrock_nova_micro.yaml"]) == 0
    assert len(captured[0]["runs"]) == 5
    assert captured[0]["planned_calls"] == 254


def test_live_command_preserves_environment_and_failure_exit(tmp_path, monkeypatch, study_file):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("AWS_PROFILE=file-profile\n")
    monkeypatch.setenv("AWS_PROFILE", "shell-profile")

    def failed(args):
        import os
        assert os.environ["AWS_PROFILE"] == "shell-profile"
        assert args == ["run", "--config", "study.yaml", "--stage", "pilot"]
        return 1

    monkeypatch.setattr(live, "main", failed)
    assert main(["live", "study.yaml"]) == 1


def test_user_launcher_registration_preserves_unrelated_commands(tmp_path):
    import shlex

    from quorum.install_cli import install
    root = tmp_path / "checkout with ' quotes"
    (root / ".venv/bin").mkdir(parents=True)
    (root / ".venv/bin/python").touch()
    home = tmp_path / "home"
    launcher = install(root, home)
    assert f"cd {shlex.quote(str(root.resolve()))}" in launcher.read_text()
    assert '"$@"' in launcher.read_text()
    assert install(root, home) == launcher
    launcher.write_text("#!/bin/sh\necho unrelated\n")
    with pytest.raises(ValueError, match="another command"):
        install(root, home)
    assert "unrelated" in launcher.read_text()


def test_blank_profile_in_deployment_template_does_not_break_aws(tmp_path, monkeypatch, study_file):
    from quorum import live_cli
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("AWS_PROFILE=\nAWS_ACCESS_KEY_ID=\n")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_ACCESS_KEY_ID", raising=False)

    def check(args):
        import os
        assert "AWS_PROFILE" not in os.environ
        assert "AWS_ACCESS_KEY_ID" not in os.environ
        return 0

    monkeypatch.setattr(live, "main", check)
    assert live_cli.main(["study.yaml"]) == 0


def test_dashboard_flag_is_forwarded(tmp_path, monkeypatch, study_file):
    from quorum import live_cli
    monkeypatch.chdir(tmp_path)
    calls = []
    monkeypatch.setattr(live, "main", lambda args: calls.append(args) or 0)
    assert live_cli.main(["study.yaml", "--live"]) == 0
    assert calls == [["run", "--config", "study.yaml", "--stage", "pilot", "--live"]]


@pytest.fixture
def study_file(tmp_path):
    base = Path(__file__).resolve().parents[1] / "configs/e1/e1_llm.yaml"
    shutil.copyfile(base, tmp_path / "base.yaml")
    (tmp_path / "study.yaml").write_text("base_config: base.yaml\n")
