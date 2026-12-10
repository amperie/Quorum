"""Existing engine recording hooks translated exclusively through StorageBackend."""

from hashlib import sha256
from uuid import UUID, uuid5

from quorum.core.agents import DecisionTick
from quorum.core.engine import Commit, Engine
from quorum.core.model_errors import diagnostic
from quorum.core.models import ModelCallRecord
from quorum.services.progress import duration, log
from quorum.storage.base import StorageBackend
from quorum.storage.errors import Unavailable
from quorum.storage.models import (
    ArtifactSpec,
    CommitBatch,
    Event,
    ModelCall,
    Owner,
    canonical,
    digest,
)


class BackendRecorder:
    def __init__(self, storage: StorageBackend, run_id: str, engine: Engine, *, continuation=False):
        if (engine.commits and not continuation) or engine.sink is not None or engine._result is not None:
            raise ValueError("Recording requires a fresh engine")
        if engine.models is not None and ((engine.models.records and not continuation) or engine.models.record_sink is not None):
            raise ValueError("Recording requires a fresh gateway")
        self.storage, self.run_id, self.engine = storage, run_id, engine
        self.codec = engine.registry.codec
        run = storage.get_run(run_id)
        if run["status"] != "queued" or run["last_commit_seq"]:
            raise ValueError("Recording requires an empty queued run")
        self.created_at, self.revision = run["created_at"], run["revision"]
        from quorum.services.projections import ProjectionBuilder
        self.projection = ProjectionBuilder(run) if run["config_json"].get("scenario") and not continuation else None
        from quorum.services.analysis_projection import AnalysisBuilder
        self.analysis = AnalysisBuilder(run) if run["config_json"].get("scenario") and not continuation else None
        self.sequence, self.previous_hash = 0, None
        self.failed = False
        self.pending_calls: list[str] = []
        self.model_records: dict[str, object] = {}
        self.commit_offset = len(engine.commits)
        self.initial_hash = self.codec.digest(engine.snapshot())
        self._commit({"engine_schema": 1, "engine_initial": self.codec.encode(engine.snapshot())},
                     self.initial_hash, engine.scheduler.time_us, int(engine.scheduler.phase), [])
        engine.sink = self
        if engine.models is not None:
            engine.models.record_sink = self.record_model

    def identity(self, name):
        return str(uuid5(UUID(self.run_id), name))

    def _write(self, action):
        # Retry the identical storage request once, never the engine/provider call.
        for attempt in range(2):
            try:
                receipt = action()
                if receipt.state != "succeeded":
                    raise Unavailable("Recording has no successful durable receipt")
                return receipt
            except (OSError, Unavailable):
                if attempt:
                    self.failed = True
                    raise

    def artifact(self, name, content, *, kind="engine_record", dependencies=()):
        media_type = {"json": "application/json", "jsonl": "application/x-ndjson",
                      "csv": "text/csv", "md": "text/markdown"}.get(name.rsplit(".", 1)[-1], "application/octet-stream")
        spec = ArtifactSpec(id=self.identity("artifact:" + name), created_at=self.created_at,
                            owner=Owner(kind="run", id=self.run_id), logical_name=name, kind=kind,
                            media_type=media_type, dependencies=list(dependencies))
        self._write(lambda: self.storage.put_artifact(spec, content, key=f"{self.run_id}:artifact:{name}"))
        return spec.id

    def _commit(self, record, state_hash, time_us, phase, events):
        batch = CommitBatch(run_id=self.run_id, seq=self.sequence + 1, previous_hash=self.previous_hash,
                            expected_revision=self.revision, sim_time_us=time_us, phase=phase,
                            state_hash=state_hash, record_json=record, events=events,
                            model_call_ids=list(self.pending_calls))
        try:
            receipt = self._write(lambda: self.storage.commit_transition(batch, key=f"{self.run_id}:commit:{batch.seq}"))
        except Exception:
            self.failed = True
            raise
        self.sequence, self.previous_hash = batch.seq, receipt.result["record_hash"]
        self.revision = receipt.result["revision"]
        self.pending_calls.clear()
        if self.sequence % 100 == 0:
            log.info("Simulation: %s durable commits; simulated time %s", self.sequence, duration(time_us))

    def append(self, commit: Commit) -> None:
        if self.failed:
            raise Unavailable("Recorder stopped after a recording failure")
        if commit.sequence != self.commit_offset + self.sequence - 1:
            raise ValueError("Engine commit is not the next boundary")
        encoded = self.codec.encode(commit)
        assert isinstance(encoded, dict)
        encoded_events = encoded["fields"]["events"]["tuple"]
        events = [Event(id=self.identity(event.event_id), created_at=self.created_at,
                        sim_time_us=event.time_us, phase=int(event.phase), actor_id=event.actor_id,
                        type=event.kind, command_id=event.causal_id,
                        # Raw events can contain all agents' views; no implicit public projection.
                        access_class="researcher-only", payload_json={"engine_event": payload})
                  for event, payload in zip(commit.events, encoded_events, strict=True)]
        self._commit({"engine_schema": 1, "engine_commit": encoded}, commit.state_hash,
                     commit.command.due_time_us, int(commit.command.phase), events)
        if self.analysis is not None:
            self.analysis.append(events, self.sequence, self.codec)
        if commit.command.kind == "core.decide" and isinstance(commit.command.payload, DecisionTick):
            log.info("Simulation: decision round %s committed", commit.command.payload.decision_index + 1,
                     extra={"execution_progress": {"rounds": commit.command.payload.decision_index + 1}})
        try:
            if self.projection is not None:
                self.projection.append(events, self.sequence)
        except Exception:
            self.projection = None
            log.warning("Explorer projection unavailable; raw evidence remains readable", exc_info=True)

    def record_model(self, record: ModelCallRecord) -> None:
        if self.failed:
            raise Unavailable("Recorder stopped after a recording failure")
        key = digest(self.codec.encode(record.request.key))
        encoded = self.codec.encode(record)
        if key in self.model_records:
            if self.model_records[key] != encoded:
                raise ValueError("Model request identity reused with different evidence")
            return
        try:
            response_bytes = canonical(encoded)
            request_bytes = canonical(self.codec.encode(record.request))
            response_id = self.artifact(f"model-{key}-record.json", response_bytes)
            name = f"model-{key}-request.json"
            spec = ArtifactSpec(id=self.identity("artifact:" + name), created_at=self.created_at,
                owner=Owner(kind="run", id=self.run_id), logical_name=name, kind="engine_record", media_type="application/json")
            offset = response_bytes.index(request_bytes)
            self._write(lambda: self.storage.put_artifact_view(spec, response_id, offset, len(request_bytes),
                sha256(request_bytes).hexdigest(), key=f"{self.run_id}:artifact:{name}"))
            request_id = spec.id
            request, result = record.request, record.result
            error = (diagnostic(result.raw_text) or {"code": result.status, "retryable": False}) if result.status != "success" else None
            call = ModelCall(id=self.identity("model:" + key), created_at=self.created_at, run_id=self.run_id,
                             actor_id=request.key.actor_id, decision_index=request.key.decision_index,
                             purpose=request.key.purpose, attempt=request.key.attempt,
                             request_hash=record.request_hash, provider=request.provider,
                             model_version=result.model_version or request.model, prompt_version=request.prompt_version,
                             status=result.status, request_artifact_id=request_id, response_artifact_id=response_id,
                             error_json=error, duration_ms=error.get("duration_ms") if error else None,
                             sampling_json={"temperature_milli": request.temperature_milli,
                                            "record_sequence": len(self.model_records)},
                             input_tokens=result.input_tokens if result.input_tokens is None or result.input_tokens >= 0 else None,
                             output_tokens=result.output_tokens if result.output_tokens is None or result.output_tokens >= 0 else None)
            self._write(lambda: self.storage.record_model_call(call, key=f"{self.run_id}:model:{key}"))
            if self.analysis is not None:
                self.analysis.model(call, encoded, self.sequence + 1, self.engine.scheduler.time_us)
        except Exception:
            self.failed = True
            raise
        self.pending_calls.append(call.id)
        self.model_records[key] = encoded
        error = diagnostic(result.raw_text) if result.status in {"provider_error", "timeout"} else {}
        log.info("Model attempt %s recorded: %s (attempt %s; actor %s; model %s; diagnostic %s)",
                 len(self.model_records), result.status, request.key.attempt, request.key.actor_id,
                 request.model, error.get("code", "none"),
                 extra={"execution_progress": {"status": result.status, "attempt": request.key.attempt}})
