"""Reset replay verifies every recorded transaction without provider access."""
from collections.abc import Callable
from pathlib import Path
from typing import Any

from quorum.core.codec import Codec
from quorum.core.engine import Commit, Engine
from quorum.core.models import ModelCallRecord, ReplayError, parse_json
from quorum.core.recording import (
    SCHEMA_VERSION,
    IncompleteRunError,
    IntegrityError,
    digest_json,
    environment_metadata,
    read_chain,
    replay_compatible,
)


class ReplayVerifier:
    def __init__(self, commits: list[Commit]) -> None:
        self.commits, self.index = commits, 0

    def append(self, commit: Commit) -> None:
        if self.index >= len(self.commits) or commit != self.commits[self.index]:
            raise IntegrityError(f"replay divergence at commit {self.index}")
        self.index += 1


def replay_run(path: Path, codec: Codec,
               build: Callable[[dict[str, Any], tuple[ModelCallRecord, ...]], Engine]) -> Engine:
    manifest = parse_json((path / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise IntegrityError("invalid manifest")
    if type(manifest.get("schema_version")) is not int or manifest["schema_version"] != SCHEMA_VERSION:
        raise IntegrityError("incompatible recording schema")
    if not replay_compatible(manifest):
        raise IntegrityError("code fingerprint differs; explicit migration required")
    if manifest.get("config_hash") != digest_json(manifest.get("inputs")):
        raise IntegrityError("configuration hash differs")
    expected_environment = environment_metadata()
    saved_environment = manifest.get("environment", {})
    if not isinstance(saved_environment, dict) or any(
        saved_environment.get(k) != expected_environment[k] for k in ("python", "rng", "dependencies")
    ):
        raise IntegrityError("runtime/dependency fingerprint differs")
    inputs = manifest["inputs"]
    if not isinstance(inputs, dict):
        raise IntegrityError("invalid recorded inputs")
    resolved = parse_json((path / "resolved_config.json").read_text(encoding="utf-8"))
    if resolved != inputs:
        raise IntegrityError("resolved configuration differs from manifest")
    commits, commit_head = read_chain(path / "commits.jsonl", codec)
    models, model_head = read_chain(path / "model_calls.jsonl", codec)
    if manifest.get("status") not in {"completed", "failed"}:
        raise IncompleteRunError(f"run not finalized; last intact commit boundary {len(commits)}")
    if (len(commits) != manifest.get("commit_count") or commit_head != manifest.get("commit_head")
            or len(models) != manifest.get("model_count") or model_head != manifest.get("model_head")):
        raise IntegrityError("recording counts or chain heads differ")
    if not all(isinstance(c, Commit) for c in commits) or not all(isinstance(m, ModelCallRecord) for m in models):
        raise IntegrityError("unexpected record type in journal")
    checked_commits = [c for c in commits if isinstance(c, Commit)]
    checked_models = tuple(m for m in models if isinstance(m, ModelCallRecord))
    engine = build(inputs, checked_models)
    if manifest.get("implementation", {}) != engine.implementation:
        raise IntegrityError("extension implementation fingerprint differs")
    metadata = {"seed": engine.config.seed, "episode_id": engine.episode_id,
                "run_id": engine.scheduler.namespace,
                "prompt_versions": sorted({r.request.prompt_version for r in checked_models}),
                "model_versions": sorted({r.result.model_version for r in checked_models if r.result.model_version})}
    if any(manifest.get(key) != value for key, value in metadata.items()):
        raise IntegrityError("run/model metadata differs")
    if engine.models is not None and engine.models.recorded is None:
        raise IntegrityError("replay factory supplied a live gateway")
    if engine.models is None and checked_models:
        raise IntegrityError("replay factory omitted the model gateway")
    if codec.digest(engine.snapshot()) != manifest.get("initial_hash"):
        raise IntegrityError("initial state differs")
    from quorum.core.agent_runtime import replay_tools
    engine.tool_replay = replay_tools(checked_commits)
    verifier = ReplayVerifier(checked_commits)
    engine.sink = verifier
    result = engine.run()
    if engine.models is not None:
        try:
            engine.models.assert_replay_consumed()
        except ReplayError as error:
            raise IntegrityError(str(error)) from error
    if verifier.index != len(checked_commits):
        raise IntegrityError(f"replay stopped before commit {verifier.index}")
    if result.status != manifest["status"]:
        raise IntegrityError("manifest status differs from replay result")
    if codec.encode(result) != manifest.get("result"):
        raise IntegrityError(f"replay result differs: {result.error}")
    if parse_json((path / "result.json").read_text(encoding="utf-8")) != manifest["result"]:
        raise IntegrityError("result projection differs")
    # Projections are checked too; corruption must not survive a successful replay claim.
    expected_events = "".join(codec.dumps(e) + "\n" for e in engine.events)
    if (path / "events.jsonl").read_text(encoding="utf-8") != expected_events:
        raise IntegrityError("event projection differs")
    if parse_json((path / "metrics.json").read_text(encoding="utf-8")) != codec.encode(engine.metrics_result):
        raise IntegrityError("metric projection differs")
    return engine
