"""Portable decision-boundary checkpoints reconstructed without provider calls."""
from quorum.core.agents import DecisionTick
from quorum.core.config import RunConfig
from quorum.core.engine import Commit
from quorum.core.extensions import load_plugin
from quorum.core.models import ModelCallRecord
from quorum.core.recording import IntegrityError, code_fingerprint, environment_metadata
from quorum.core.replay import ReplayVerifier
from quorum.runner import build_engine


def decision_boundary(engine, round_index):
    if type(round_index) is not int or round_index < 0:
        raise ValueError("Decision round must be a nonnegative integer")
    target = engine.config.start_time_us + round_index * engine.config.decision_interval_us
    while True:
        command = engine.scheduler.peek()
        if command is None or command.due_time_us >= engine.config.end_time_us:
            raise ValueError("Decision round is outside the scenario horizon")
        if command.due_time_us > target:
            raise ValueError("Decision round precedes the current boundary")
        if command.due_time_us == target:
            return command
        if not engine.step():
            raise ValueError("Decision round is unreachable")


def checkpoint_digest(engine):
    snapshot = engine.snapshot()
    # The initial recorder boundary is canonical in both modes. Subsequent
    # boundaries must match the selected commit identity for storage registration.
    if len(engine.commits) == getattr(engine, "branch_commit_offset", 0):
        return engine.registry.codec.digest(snapshot)
    return engine.state_digest(snapshot)


def capture(engine, config):
    if not load_plugin(config.scenario).replay_checkpoints:
        raise ValueError("Pack has not opted into replay checkpoints")
    command = next((c for c in engine.scheduler.snapshot().pending if c.kind == "core.decide"), None)
    first = engine.scheduler.peek()
    if (engine._result is not None or command is None or first is None
            or first.due_time_us != command.due_time_us or not isinstance(command.payload, DecisionTick)):
        raise ValueError("Checkpoint requires a live boundary before a decision")
    codec = engine.registry.codec
    offset = getattr(engine, "branch_commit_offset", 0)
    model_offset = getattr(engine, "branch_model_offset", 0)
    return {"schema_version": 1, "config": config.model_dump(),
            "code": code_fingerprint(), "environment": environment_metadata(),
            "implementation": engine.implementation,
            "round_index": command.payload.decision_index, "fork_time_us": command.due_time_us,
            "base": getattr(engine, "branch_origin", None),
            "commits": [codec.encode(c) for c in engine.commits[offset:]],
            "models": [codec.encode(m) for m in engine.snapshot().model_calls[model_offset:]],
            "state_hash": checkpoint_digest(engine)}


def restore(checkpoint, base=None):
    if type(checkpoint.get("schema_version")) is not int or checkpoint.get("schema_version") != 1 or checkpoint.get("code") != code_fingerprint():
        raise IntegrityError("Checkpoint schema/code differs")
    environment = environment_metadata()
    if any(checkpoint.get("environment", {}).get(k) != environment[k]
           for k in ("python", "rng", "dependencies")):
        raise IntegrityError("Checkpoint environment differs")
    config = RunConfig.model_validate(checkpoint["config"])
    if not load_plugin(config.scenario).replay_checkpoints:
        raise IntegrityError("Pack does not support checkpoint restoration")
    probe = build_engine(config, recorded=())
    if probe.implementation != checkpoint["implementation"]:
        raise IntegrityError("Checkpoint pack implementation differs")
    codec = probe.registry.codec
    models = tuple(codec.decode(m) for m in checkpoint["models"])
    commits = [codec.decode(c) for c in checkpoint["commits"]]
    if not all(isinstance(m, ModelCallRecord) for m in models) or not all(isinstance(c, Commit) for c in commits):
        raise IntegrityError("Invalid checkpoint records")
    if bool(checkpoint.get("base")) != (base is not None):
        raise IntegrityError("Checkpoint ancestry is required")
    engine = base if base is not None else build_engine(config, recorded=models)
    if base is not None and engine.models:
        engine.models.recorded = tuple(engine.models.records) + models
    if engine.models and (engine.models.recorded is None or engine.models.adapter is not None):
        raise IntegrityError("Checkpoint restoration requires an offline model gateway")
    from quorum.core.agent_runtime import replay_tools
    engine.tool_replay = replay_tools(commits)
    verifier = ReplayVerifier(commits)
    engine.sink = verifier
    for _ in commits:
        if not engine.step():
            raise IntegrityError("Checkpoint prefix ended early")
    if engine.models:
        engine.models.assert_replay_consumed()
    command = next((c for c in engine.scheduler.snapshot().pending if c.kind == "core.decide"), None)
    if (checkpoint_digest(engine) != checkpoint["state_hash"] or command is None
            or command.kind != "core.decide" or command.payload.decision_index != checkpoint["round_index"]
            or command.due_time_us != checkpoint["fork_time_us"]):
        raise IntegrityError("Checkpoint boundary differs")
    engine.sink = None
    return engine
