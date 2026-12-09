"""Single-writer run evidence. Query tables are built only during ingestion."""

import base64
import json
import os
from copy import deepcopy
from hashlib import sha256
from uuid import UUID, uuid5

from .errors import Conflict, IntegrityError, Unavailable
from .models import (
    ArtifactSpec,
    CommitBatch,
    ModelCall,
    Receipt,
    canonical,
    canonical_commit_hash,
    digest,
    validate_artifact_bytes,
)
from .references import RecordPool


def records(stream, *, ingest_graph=None):
    """Yield verified frames; a torn final line is an explicitly incomplete tail."""
    previous = None
    sealed = False
    pool = ingest_graph if ingest_graph is not None else RecordPool()
    for line in stream:
        if sealed:
            raise IntegrityError("Data follows raw recording seal")
        if not line.endswith(b"\n"):
            return
        try:
            frame = json.loads(line)
            body = frame["body"]
            if not isinstance(body, dict) or not isinstance(body.get("record"), dict):
                raise IntegrityError("Invalid raw frame structure")
            if body["previous"] != previous or digest(body) != frame["hash"]:
                raise IntegrityError("Raw recording checksum or chain mismatch")
            previous = frame["hash"]
            record = body["record"]
            if record.get("format") == "quorum.record-frame.v1":
                if set(record) != {"format", "records", "value"}:
                    raise IntegrityError("Invalid reference frame")
                pool.add(record["records"])
                value = record["value"]
                if (ingest_graph is not None and isinstance(value, dict)
                        and value.get("type") == "operation" and value.get("method") == "commit_transition"):
                    from .ingest_graph import PackedCommit
                    pool.prepare(value)
                    record = PackedCommit(value)
                else:
                    record = pool.decode(value)
            if not isinstance(record, dict):
                raise IntegrityError("Invalid logical raw record")
            sealed = record.get("type") == "seal"
            yield record
        except (ValueError, KeyError, TypeError) as exc:
            raise IntegrityError("Malformed raw recording") from exc


class RawRunWriter:
    """Only the three recording operations; no query-store access after creation."""

    def __init__(self, stream, run, max_artifact_bytes):
        self.stream, self.run = stream, deepcopy(run)
        self.max_artifact_bytes = max_artifact_bytes
        self.previous = None
        self.failed = False
        self.receipts = {}
        self.artifacts, self.calls = set(), set()
        self.artifact_names, self.call_keys = set(), set()
        self.event_ids = set()
        self.event_order = (0, 0)
        self.pool = RecordPool()
        if run["status"] != "queued" or run["last_commit_seq"]:
            raise Conflict("Raw recording requires an empty queued run")
        self._append({"type": "header", "format": 1, "run": run})

    def _append(self, record):
        if self.failed or self.stream.closed:
            raise Unavailable("Raw writer is closed or failed")
        value = self.pool.encode(record)
        body = {"previous": self.previous, "record": {"format": "quorum.record-frame.v1",
                "records": self.pool.added, "value": value}}
        encoded = canonical(body)
        self.pool.added.clear()
        checksum = sha256(encoded).hexdigest()
        content = b'{"body":' + encoded + b',"hash":"' + checksum.encode("ascii") + b'"}\n'
        try:
            if self.stream.write(content) != len(content):
                raise OSError("Short raw recording write")
            self.stream.flush()
            os.fsync(self.stream.fileno())
        except BaseException:
            self.failed = True
            raise
        self.previous = checksum

    def _existing(self, key, request):
        if not isinstance(key, str) or not 0 < len(key) <= 200:
            raise ValueError("Provide a stable idempotency key")
        if self.failed:
            raise Unavailable("Raw writer failed")
        if key in self.receipts:
            fingerprint, receipt = self.receipts[key]
            if fingerprint != digest(request):
                raise Conflict("Raw idempotency key reused with different content")
            return receipt.model_copy(deep=True)

    def _write(self, key, request, result):
        self._append({"type": "operation", "key": key, **request})
        receipt = Receipt(operation_id=str(uuid5(UUID(self.run["id"]), key)), result=result)
        self.receipts[key] = digest(request), receipt
        return receipt.model_copy(deep=True)

    def get_run(self, run_id):
        if run_id != self.run["id"]:
            raise Conflict("Foreign raw recording run")
        return deepcopy(self.run)

    def put_artifact(self, spec, content, *, key):
        spec = ArtifactSpec.model_validate(spec)
        if not isinstance(content, bytes) or len(content) > self.max_artifact_bytes:
            raise ValueError("Artifact exceeds upload limit")
        validate_artifact_bytes(spec.model_dump(mode="json"), content)
        request = {"method": "put_artifact", "spec": spec.model_dump(mode="json"),
                   "content": base64.b64encode(content).decode("ascii")}
        existing = self._existing(key, request)
        if existing:
            return existing
        if spec.owner.kind != "run" or spec.owner.id != self.run["id"]:
            raise Conflict("Foreign raw artifact")
        if (spec.id in self.artifacts or spec.logical_name in self.artifact_names
                or not set(spec.dependencies) <= self.artifacts):
            raise Conflict("Duplicate artifact or missing dependency")
        receipt = self._write(key, request, {"artifact_id": spec.id})
        self.artifacts.add(spec.id)
        self.artifact_names.add(spec.logical_name)
        return receipt

    def put_artifact_view(self, spec, source_id, offset, size_bytes, checksum, *, key):
        spec = ArtifactSpec.model_validate(spec)
        request = {"method": "put_artifact_view", "spec": spec.model_dump(mode="json"),
            "source_id": source_id, "offset": offset, "size_bytes": size_bytes, "checksum": checksum}
        existing = self._existing(key, request)
        if existing:
            return existing
        if (source_id not in self.artifacts or spec.owner.model_dump() != {"kind": "run", "id": self.run["id"]}
                or spec.id in self.artifacts or spec.logical_name in self.artifact_names):
            raise Conflict("Invalid raw artifact view")
        if type(offset) is not int or type(size_bytes) is not int or offset < 0 or not 0 <= size_bytes <= self.max_artifact_bytes:
            raise ValueError("Invalid raw artifact view range")
        receipt = self._write(key, request, {"artifact_id": spec.id})
        self.artifacts.add(spec.id)
        self.artifact_names.add(spec.logical_name)
        return receipt

    def record_model_call(self, call, *, key):
        call = ModelCall.model_validate(call)
        request = {"method": "record_model_call", "call": call.model_dump(mode="json")}
        existing = self._existing(key, request)
        if existing:
            return existing
        identity = call.actor_id, call.decision_index, call.purpose, call.attempt
        if call.run_id != self.run["id"] or call.id in self.calls or identity in self.call_keys:
            raise Conflict("Foreign or duplicate model call")
        if any(id and id not in self.artifacts for id in (call.request_artifact_id, call.response_artifact_id)):
            raise Conflict("Missing model evidence")
        receipt = self._write(key, request, {"id": call.id})
        self.calls.add(call.id)
        self.call_keys.add(identity)
        return receipt

    def commit_transition(self, batch, *, key):
        batch = CommitBatch.model_validate(batch)
        request = {"method": "commit_transition", "batch": batch.model_dump(mode="json")}
        existing = self._existing(key, request)
        if existing:
            return existing
        run = self.run
        if (batch.run_id != run["id"] or batch.seq != run["last_commit_seq"] + 1
                or batch.previous_hash != run["last_commit_hash"] or batch.expected_revision != run["revision"]):
            raise Conflict("Raw commit is not the next boundary")
        if not set(batch.model_call_ids) <= self.calls or not set(batch.artifact_ids) <= self.artifacts:
            raise Conflict("Missing commit evidence")
        order, new_ids = self.event_order, set()
        for event in batch.events:
            if (event.sim_time_us, event.phase) < order or event.id in self.event_ids or event.id in new_ids:
                raise Conflict("Invalid raw event order or identity")
            if any(id not in self.event_ids and id not in new_ids for id in event.source_event_ids):
                raise Conflict("Missing event source")
            if event.payload_artifact_id and event.payload_artifact_id not in self.artifacts:
                raise Conflict("Missing event payload")
            order = event.sim_time_us, event.phase
            new_ids.add(event.id)
        record_hash = canonical_commit_hash(request["batch"])
        result = {"seq": batch.seq, "record_hash": record_hash, "revision": run["revision"] + 1}
        receipt = self._write(key, request, result)
        run.update(last_commit_seq=batch.seq, last_commit_hash=record_hash, revision=result["revision"], status="running")
        self.event_order = order
        self.event_ids.update(new_ids)
        return receipt

    def close(self):
        if not self.stream.closed:
            try:
                if not self.failed:
                    self._append({"type": "seal"})
            finally:
                self.stream.close()


def apply_record(backend, record):
    """Explicit whitelist: a raw file cannot dispatch arbitrary backend methods."""
    key = record["key"]
    if record["method"] == "commit_transition":
        return backend.commit_transition(CommitBatch.model_validate(record["batch"]), key=key)
    if record["method"] == "record_model_call":
        return backend.record_model_call(ModelCall.model_validate(record["call"]), key=key)
    if record["method"] == "put_artifact_view":
        return backend.put_artifact_view(ArtifactSpec.model_validate(record["spec"]), record["source_id"],
            record["offset"], record["size_bytes"], record["checksum"], key=key)
    if record["method"] == "put_artifact":
        return backend.put_artifact(ArtifactSpec.model_validate(record["spec"]),
                                    base64.b64decode(record["content"], validate=True), key=key)
    raise IntegrityError("Unknown raw recording operation")
