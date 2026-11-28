import http.client
import json
import socket
import subprocess
import sys

import pytest
import yaml
from dotenv import dotenv_values

from quorum.web.process import init_token, main, manage, request
from quorum.web.server import configuration


@pytest.fixture
def deployment(tmp_path):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"web": {"port": port, "startup_timeout_seconds": 20, "log_file": "logs/ui.log"},
                                    "storage": {"backend": "file", "file": {"root": "store"}, "secrets_file": "secrets.env"}}))
    return path


def test_token_initialization_preserves_secrets_and_relative_paths(deployment):
    env = deployment.parent / "secrets.env"
    env.write_text("OTHER_SECRET=keep-this\nQUORUM_EXPLORER_TOKEN=\n")
    assert init_token(deployment)["status"] == "created"
    before = env.read_bytes()
    assert init_token(deployment)["status"] == "existing" and env.read_bytes() == before
    values = dotenv_values(env)
    assert values["OTHER_SECRET"] == "keep-this"
    web, token, _ = configuration(deployment)
    assert len(token) >= 32 and web.log_file == deployment.parent / "logs/ui.log"
    assert token == values["QUORUM_EXPLORER_TOKEN"]


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
def test_real_cli_lifecycle_and_instance_fencing(deployment, host):
    data = yaml.safe_load(deployment.read_text())
    data["web"]["host"] = host
    data["web"]["allowed_hosts"] = ["z440"]  # Local lifecycle probes remain available.
    deployment.write_text(yaml.safe_dump(data))
    init_token(deployment)
    web, token, config_id = configuration(deployment)
    assert manage("status", deployment)["status"] == "stopped"
    try:
        # Exercise the public command dispatcher in a separate process.
        result = subprocess.run([sys.executable, "-m", "quorum", "ui", "start", "--config", str(deployment)],
                                capture_output=True, text=True, timeout=40)
        assert result.returncode == 0, result.stderr
        started = json.loads(result.stdout)
        assert started["status"] == "running" and token not in result.stdout + result.stderr
        assert manage("start", deployment)["instance_id"] == started["instance_id"]
        assert manage("status", deployment)["instance_id"] == started["instance_id"]
        with pytest.raises(ValueError, match="401"):
            request(web, "wrong", config_id)
        with pytest.raises(ValueError, match="409"):
            request(web, token, config_id, "stale-instance")
        with pytest.raises(ValueError, match="another configuration"):
            request(web, token, "different-config")
        other = deployment.with_name("other.yaml")
        other.write_bytes(deployment.read_bytes())
        with pytest.raises(ValueError, match="another configuration"):
            manage("stop", other)
        assert manage("status", deployment)["status"] == "running"
    finally:
        manage("stop", deployment)
    assert manage("status", deployment)["status"] == "stopped"
    assert manage("stop", deployment)["status"] == "stopped"
    assert token not in web.log_file.read_text()


def test_invalid_settings_and_short_token_fail_before_launch(deployment, capsys):
    (deployment.parent / "secrets.env").write_text("QUORUM_EXPLORER_TOKEN=short-secret\n")
    assert main(["start", "--config", str(deployment)]) == 2
    assert "short-secret" not in capsys.readouterr().err
    assert not (deployment.parent / "logs/ui.log").exists()
    data = yaml.safe_load(deployment.read_text())
    data["web"]["host"] = "not-an-address"
    deployment.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        configuration(deployment)


def test_environment_template_names_and_log_collision_rejected(deployment):
    data = yaml.safe_load(deployment.read_text())
    data["web"]["token_env"] = "BAD\nINJECTION"
    deployment.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        init_token(deployment)
    data["web"]["token_env"] = "TOKEN"
    data["web"]["log_file"] = "secrets.env"
    deployment.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="log must differ"):
        init_token(deployment)


def test_failed_startup_is_reported_and_does_not_leave_a_server(deployment):
    init_token(deployment)
    data = yaml.safe_load(deployment.read_text())
    data["web"]["expected_store_id"] = "deliberately-wrong-store"
    deployment.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="server exited"):
        manage("start", deployment)
    assert manage("status", deployment)["status"] == "stopped"


def test_shutdown_retries_reset_before_confirming_refusal(deployment, monkeypatch):
    init_token(deployment)
    answers = iter([{"instance_id": "instance"}, {}, ConnectionAbortedError(),
                    http.client.RemoteDisconnected(), None])
    def probe(*args):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr("quorum.web.process.request", probe)
    monkeypatch.setattr("quorum.web.process.time.sleep", lambda seconds: None)
    assert manage("stop", deployment)["status"] == "stopped"
