import pytest
from pydantic import ValidationError

from quorum.cli import main
from quorum.core.config import ActorConfig, EngineConfig, RunConfig, load_config


@pytest.mark.parametrize("field,value", [
    ("schema_version", "2"), ("seed", -1), ("seed", True), ("seed", "1"),
    ("start_time_us", -1), ("end_time_us", 0), ("decision_interval_us", 0),
    ("max_events", 0), ("max_proposals_per_decision", 0),
    ("max_payload_bytes", 0), ("recording_path", " "),
])
def test_invalid_engine(field, value):
    with pytest.raises(ValidationError):
        EngineConfig(**{field: value})


def test_cross_field_and_unknown_settings():
    with pytest.raises(ValidationError):
        EngineConfig(start_time_us=30, end_time_us=30)
    with pytest.raises(ValidationError):
        EngineConfig(unrecognized=1)
    with pytest.raises(ValidationError):
        EngineConfig(model_budget={"max_calls": -1})
    with pytest.raises(ValidationError):
        RunConfig(scenario="toy_transfer", engine=EngineConfig(),
                  actors=[ActorConfig(actor_id="A"), ActorConfig(actor_id="A")])


def test_valid_config_offline(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert main(["validate", "--config", "configs/toy.yaml", "--output", str(tmp_path / "new")]) == 0
    assert '"valid": true' in capsys.readouterr().out


def test_existing_output_is_not_modified(tmp_path, capsys):
    sentinel = tmp_path / "sentinel"
    sentinel.write_text("keep")
    assert main(["run", "--config", "configs/toy.yaml", "--output", str(tmp_path)]) == 2
    assert "already exists" in capsys.readouterr().err
    assert sentinel.read_text() == "keep"


@pytest.mark.parametrize("command,args", [
    ("run", ["--config", "configs/toy.yaml"]),
    ("replay", ["--run", "missing"]),
])
def test_unfinished_execution_never_claims_success(command, args, capsys):
    assert main([command, *args]) == 2
    assert "unsupported-stage" in capsys.readouterr().err


@pytest.mark.parametrize("content", [
    "scenario: x\nscenario: y\n",
    "engine: {seed: 1, seed: 2}\n",
    "!!python/object/apply:os.system ['echo unsafe']",
    "[]", "null", "1: value",
])
def test_malformed_yaml_rejected(tmp_path, content):
    from yaml import YAMLError
    path = tmp_path / "bad.yaml"
    path.write_text(content)
    with pytest.raises((ValueError, YAMLError)):
        load_config(path)


def test_unknown_actor_fields():
    with pytest.raises(ValidationError):
        ActorConfig(actor_id="A", priority=1)


def test_dangling_path_rejected(monkeypatch, tmp_path):
    from quorum.core.config import check_output
    monkeypatch.setattr("quorum.core.config.os.path.lexists", lambda _: True)
    with pytest.raises(ValueError, match="already exists"):
        check_output(tmp_path / "dangling")


def test_nested_unknown_and_strict_budget():
    for budget in [{"extra": 1}, {"max_tokens": True}, {"max_calls": "3"}]:
        with pytest.raises(ValidationError):
            EngineConfig(model_budget=budget)


def test_cli_bad_seed_and_missing_config(tmp_path, capsys):
    assert main(["validate", "--config", "configs/toy.yaml", "--seed", "-1"]) == 2
    assert main(["validate", "--config", str(tmp_path / "absent")]) == 2
    assert "error:" in capsys.readouterr().err


def test_validation_does_not_open_network(monkeypatch, tmp_path):
    import socket
    def forbidden(*args, **kwargs):
        raise AssertionError("validation attempted network access")
    monkeypatch.setattr(socket, "socket", forbidden)
    assert main(["validate", "--config", "configs/toy.yaml",
                 "--output", str(tmp_path / "new")]) == 0
