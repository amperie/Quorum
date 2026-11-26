"""Exercise the public embedding API with external scheduled actions in a fresh process."""
import json
import sys
from pathlib import Path

import yaml

from quorum.core.config import RunConfig
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.core.recording import RunRecorder
from quorum.core.replay import replay_run
from quorum.runner import build_engine, run_artifacts, write_artifacts


def build(inputs, models):
    engine = build_engine(RunConfig.model_validate(inputs["config"]), recorded=models)
    identities = {}
    for action in inputs["actions"]:
        payload = dict(action["payload"])
        for key, value in payload.items():
            if isinstance(value, str) and value.startswith("@"):
                reference, separator, suffix = value[1:].partition(":")
                payload[key] = identities[reference] + (separator + suffix if separator else "")
        command = engine.scheduler.schedule(ScheduledRequest(due_time_us=action["time"], phase=Phase.ACTION,
            actor_id=action["actor"], kind=action["kind"],
            payload=engine.registry.actions[action["kind"]](**payload)))
        if "id" in action:
            identities[action["id"]] = command.command_id
    return engine


def main():
    if sys.argv[1] == "network-probe":
        import socket
        with socket.socket() as connection:
            connection.connect(("127.0.0.1", 1))
        raise AssertionError("network guard did not run")
    if sys.argv[1] == "run":
        inputs = yaml.safe_load(Path(sys.argv[2]).read_text(encoding="utf-8"))
        path = Path(sys.argv[3])
        engine = build(inputs, ())
        RunRecorder(path, engine, inputs, artifact_writer=write_artifacts).finish()
        (path / "final-state.json").write_text(engine.registry.codec.dumps(engine.state), encoding="utf-8")
    else:
        path = Path(sys.argv[2])
        inputs = json.loads((path / "manifest.json").read_text(encoding="utf-8"))["inputs"]
        codec = build(inputs, ()).registry.codec
        engine = replay_run(path, codec, build)
        for name, expected in run_artifacts(engine).items():
            assert (path / name).read_text(encoding="utf-8") == expected, name
        assert codec.loads((path / "final-state.json").read_text(encoding="utf-8")) == engine.state
    result = engine.run()
    print(json.dumps({"status": result.status, "error": result.error, "final_hash": result.final_hash,
                      "replay_verified": sys.argv[1] == "replay"}))
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
