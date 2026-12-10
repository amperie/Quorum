"""Reset replay through the existing engine/codec/verifier and public storage API."""
from time import perf_counter
from typing import cast

from quorum.core.config import RunConfig
from quorum.core.engine import Commit
from quorum.core.models import ModelCallRecord, parse_json
from quorum.core.recording import (
    IncompleteRunError,
    IntegrityError,
    environment_metadata,
    replay_compatible,
)
from quorum.core.replay import ReplayVerifier
from quorum.runner import build_engine, run_artifacts
from quorum.services.progress import log
from quorum.services.timing import TimedStorage
from quorum.storage.base import StorageBackend
from quorum.storage.models import Event, EventQuery, Owner, canonical_commit_hash, digest


class EngineReplay:
    def __init__(self, storage: StorageBackend):
        self.storage = storage

    def replay(self, run_id):
        if not isinstance(self.storage, TimedStorage):
            return EngineReplay(cast(StorageBackend, TimedStorage(self.storage))).replay(run_id)
        started = perf_counter()
        log.info("Replay: loading and verifying stored evidence (no provider calls)")
        run = self.storage.get_run(run_id)
        coverage = self.storage.analysis_publication(run_id)
        if coverage and coverage["history"] != "materialized":
            from quorum.storage.errors import UnsupportedCapability
            raise UnsupportedCapability("Full history is archived; materialize the archive before replay")
        if run["status"] not in {"completed", "failed", "cancelled"}:
            raise IncompleteRunError(f"Run not finalized; last durable boundary {run['last_commit_seq']}")
        artifacts = {a.logical_name: a.id for a in self.storage.list_artifacts(Owner(kind="run", id=run_id))}
        def read(name):
            if name not in artifacts:
                raise IntegrityError("Required run artifact is missing: " + name)
            return self.storage.read_artifact(artifacts[name]).decode("utf-8")
        initial, manifest = [parse_json(read(name)) for name in ("manifest.initial.json", "manifest.final.json")]
        if not isinstance(initial, dict) or not isinstance(manifest, dict):
            raise IntegrityError("Invalid run manifest")
        if any(manifest.get(k) != v for k, v in initial.items()):
            raise IntegrityError("Initial/final provenance differs")
        if type(manifest.get("schema_version")) is not int or manifest.get("schema_version") != 1 or not replay_compatible(manifest):
            raise IntegrityError("Recording schema or code fingerprint differs")
        if not isinstance(manifest.get("environment"), dict) or not isinstance(manifest.get("artifacts"), dict):
            raise IntegrityError("Invalid manifest metadata")
        if manifest.get("inputs") != run["config_json"] or manifest.get("config_hash") != digest(run["config_json"]):
            raise IntegrityError("Scientific configuration differs")
        environment = environment_metadata()
        if any(manifest["environment"].get(k) != environment[k] for k in ("python", "rng", "dependencies")):
            raise IntegrityError("Runtime/dependency fingerprint differs")
        config = RunConfig.model_validate(manifest["inputs"])
        probe = build_engine(config, recorded=())
        lineage = self.storage.get_lineage(run_id)
        branch = lineage[0]["changes_json"] if lineage else None
        if manifest.get("branch") != branch:
            raise IntegrityError("Branch lineage differs from immutable recording")
        if branch:
            from quorum.services.branching import prepare_branch
            probe = prepare_branch(self.storage, branch, config, recorded=())
        codec = probe.registry.codec
        if manifest.get("implementation") != probe.implementation:
            raise IntegrityError("Scenario extension implementation differs")
        if manifest.get("run_id") != probe.scheduler.namespace or manifest.get("episode_id") != probe.episode_id:
            raise IntegrityError("Run namespace or episode differs")
        rows = sorted(self.storage.read_model_calls(run_id), key=lambda row: row["sampling_json"]["record_sequence"])
        models = []
        for index, row in enumerate(rows):
            if row["sampling_json"]["record_sequence"] != index:
                raise IntegrityError("Model recording sequence has a gap")
            record = codec.loads(self.storage.read_artifact(row["response_artifact_id"]).decode())
            request = codec.loads(self.storage.read_artifact(row["request_artifact_id"]).decode())
            if (not isinstance(record, ModelCallRecord) or record.request != request
                    or record.request_hash != row["request_hash"] or codec.digest(request) != row["request_hash"]
                    or record.result.status != row["status"]):
                raise IntegrityError("Recorded model evidence differs")
            models.append(record)
        if len(models) != manifest.get("model_count"):
            raise IntegrityError("Model record count differs")
        commits = self.storage.read_commits(run_id)
        previous = None
        for index, commit in enumerate(commits, 1):
            if (commit["seq"] != index or commit["previous_hash"] != previous
                    or canonical_commit_hash(commit) != commit["record_hash"]
                    or commit["record_json"].get("engine_schema") != 1):
                raise IntegrityError("Canonical storage commit chain differs")
            previous = commit["record_hash"]
        if (not commits or len(commits) != manifest.get("commit_count") or len(commits) != run["last_commit_seq"]
                or previous != manifest.get("commit_head") or previous != run["last_commit_hash"]):
            raise IntegrityError("Run boundary differs from its recording")
        snapshot = probe.snapshot()
        if (codec.encode(snapshot) != commits[0]["record_json"].get("engine_initial")
                or codec.digest(snapshot) != manifest.get("initial_hash")
                or commits[0]["state_hash"] != manifest["initial_hash"]):
            raise IntegrityError("Initial state differs")
        decoded = [codec.decode(c["record_json"]["engine_commit"]) for c in commits[1:]]
        if not all(isinstance(c, Commit) for c in decoded):
            raise IntegrityError("Unexpected engine record")
        for stored, actual in zip(commits[1:], decoded):
            if stored["state_hash"] != actual.state_hash:
                raise IntegrityError("State hash projection differs")
            if len(stored["events"]) != len(actual.events) or any(
                row["payload_json"] != {"engine_event": codec.encode(event)} or row["type"] != event.kind
                or row["sim_time_us"] != event.time_us or row["phase"] != int(event.phase)
                or row["actor_id"] != event.actor_id or row["access_class"] != "researcher-only"
                for row, event in zip(stored["events"], actual.events)
            ):
                raise IntegrityError("Stored events differ from engine events")
        expected_events = [event for c in commits for event in c["events"]]
        actual_events, after, high = [], 0, None
        while True:
            page = self.storage.read_events(EventQuery(run_id=run_id, after_seq=after, through_seq=high))
            high = page.high_water
            if not page.items:
                break
            actual_events.extend({k: e[k] for k in Event.model_fields} for e in page.items)
            after = page.items[-1]["seq"]
        if actual_events != expected_events:
            raise IntegrityError("Event query projection differs")
        engine = (prepare_branch(self.storage, branch, config, recorded=tuple(models)) if branch
                  else build_engine(config, recorded=tuple(models)))
        if engine.models is not None and engine.models.recorded is None:
            raise IntegrityError("Replay supplied a live gateway")
        if engine.models is None and models:
            raise IntegrityError("Replay omitted the recorded gateway")
        from quorum.core.agent_runtime import replay_tools
        engine.tool_replay = replay_tools(decoded)
        verifier = ReplayVerifier(decoded)
        engine.sink = verifier
        log.info("Replay: evidence loaded; replaying simulation")
        result = engine.run((lambda: verifier.index == len(decoded)) if run["status"] == "cancelled" else None)
        log.info("Replay: simulation finished; checking final hashes and artifacts")
        if engine.models is not None:
            engine.models.assert_replay_consumed()
        if verifier.index != len(decoded) or codec.encode(result) != manifest.get("result"):
            raise IntegrityError("Exact engine replay diverged")
        if result.status != run["status"] or result.status != manifest.get("status"):
            raise IntegrityError("Final status differs")
        expected = {"result.json": codec.dumps(result), "metrics.json": codec.dumps(engine.metrics_result),
                    "final_state.json": codec.dumps(engine.snapshot()), **run_artifacts(engine)}
        if set(expected) != set(manifest.get("artifacts", {})):
            raise IntegrityError("Result artifact inventory differs")
        for name, content in expected.items():
            if read(name) != content or digest(content) != manifest["artifacts"][name]:
                raise IntegrityError("Result artifact projection differs: " + name)
        timing = self.storage.report()
        timing["total_seconds"] = perf_counter() - started
        timing["other_seconds"] = max(0, timing["total_seconds"] - timing["storage_seconds"])
        return {"run_id": run_id, "status": result.status, "final_hash": result.final_hash,
                "replay_verified": True, "timing": timing}
