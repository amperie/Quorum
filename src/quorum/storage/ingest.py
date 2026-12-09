"""Build query tables in one isolated transaction after a raw run has closed."""

import gzip
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
from tempfile import TemporaryFile

from .common import TransactionalBackend
from .errors import Conflict, IntegrityError
from .models import ArtifactSpec, canonical_commit_hash, now, uid


class IngestProjection(TransactionalBackend):
    _recording_projection = True

    def __init__(self, backend, state, run_id):
        super().__init__(backend.config, backend.access)
        self.backend, self.state = backend, state
        self.run_id = run_id
        table = state["operations"]
        self.complete_operation_index = hasattr(table, "rows")
        self.operations = ({row["key"]: row["id"] for row in table.rows.values()}
                           if hasattr(table, "rows") else {})
        self.positions = {}
        from .chunks import ChunkWriter
        self.chunks = ChunkWriter(self)
        self.graph = None
        from .references import RecordPool
        self.scoped = RecordPool(experiment_id=state["runs"][run_id]["experiment_id"])

    def apply_record(self, record, graph):
        from .raw import apply_record
        self.graph = graph
        try:
            return apply_record(self, record)
        finally:
            self.graph = None

    def _request_hash(self, value):
        return self.graph.digest(value) if self.graph is not None else super()._request_hash(value)

    def _commit_hash(self, request):
        return canonical_commit_hash(request, hash_value=self._request_hash)

    def _insert(self, state, table, row):
        if self.graph is None or table not in {"run_commits", "events"}:
            return super()._insert(state, table, row)
        if row["id"] in state[table]:
            raise Conflict("Record ID already exists")
        field = "record_json" if table == "run_commits" else "payload_json"
        from .ownership import own_row
        value = self.scoped.rescope(row[field], self.graph)
        nodes = state["record_payloads"]
        if hasattr(nodes, "prefetch"):
            nodes.prefetch(self.scoped.added)
        for identity, node in self.scoped.added.items():
            existing = nodes.get(identity)
            if existing is not None and existing != node:
                raise IntegrityError("Record reference content differs")
            nodes[identity] = node
        self.scoped.added.clear()
        packed = {**own_row(state, table, row), field: value, "record_encoding": 1}
        if table == "run_commits":
            packed["events"] = [event["id"] for event in row["events"]]
        state[table][row["id"]] = deepcopy(packed)

    def open(self):
        return self

    def close(self):
        pass

    @contextmanager
    def _transaction(self, write=False):
        # An exception aborts the enclosing publication transaction in its entirety.
        yield self.state

    def _find_operation(self, state, key):
        id = self.operations.get(key)
        if not id and self.complete_operation_index:
            return None
        return state["operations"][id] if id else self.backend._find_operation(state, key)

    def _mutation(self, kind, request, key, change):
        receipt = super()._mutation(kind, request, key, change)
        self.operations[key] = receipt.operation_id
        return receipt

    def _event_position(self, state, run_id):
        if run_id not in self.positions:
            self.positions[run_id] = self.backend._event_position(state, run_id)
        return self.positions[run_id]

    def _commit(self, state, run_id, seq):
        return self.backend._commit(state, run_id, seq)

    def commit_transition(self, batch, *, key):
        previous = self.state["runs"][batch.run_id]["last_commit_seq"]
        receipt = super().commit_transition(batch, key=key)
        if batch.seq > previous:
            seq, order = self.positions.get(batch.run_id, (0, (0, 0)))
            if batch.events:
                last = batch.events[-1]
                order = last.sim_time_us, last.phase
            self.positions[batch.run_id] = seq + len(batch.events), order
        return receipt

    def put_raw_stream(self, spec, stream, *, key):
        """Publish the managed raw log without materializing its logical bytes."""
        self.chunks.flush()
        spec = ArtifactSpec.model_validate(spec).model_dump(mode="json")
        if spec["kind"] != "raw_recording" or spec["dependencies"]:
            raise ValueError("Streaming ingestion is reserved for raw logs")
        checksum, size = sha256(), 0
        with TemporaryFile() as encoded:
            with gzip.GzipFile(fileobj=encoded, mode="wb", filename="", mtime=0, compresslevel=6) as compressed:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > self.config.artifacts.max_upload_bytes:
                        raise ValueError("Raw recording exceeds upload limit")
                    checksum.update(chunk)
                    compressed.write(chunk)
            stored_size = encoded.tell()
            encoded.seek(0)
            physical_hash = sha256()
            while chunk := encoded.read(1024 * 1024):
                physical_hash.update(chunk)
            def publish(state, operation):
                self._owner(state, spec["owner"])
                if spec["id"] in state["artifacts"] or any(
                        a["owner"] == spec["owner"] and a["logical_name"] == spec["logical_name"]
                        for a in state["artifacts"].values()):
                    raise Conflict("Artifact identity or logical name already exists")
                from .ownership import blob_location
                location = blob_location(state, spec["owner"])
                blob = {**location, "id": uid(), "sha256": checksum.hexdigest(), "size_bytes": size,
                        "state": "ready", "encoding": "gzip", "stored_size_bytes": stored_size,
                        "object_key": f"{location['owner_prefix']}/stream-v1-{checksum.hexdigest()}", "created_at": now()}
                encoded.seek(0)
                blob["version_id"] = self.backend._publish_recording_blob(blob, encoded)
                with self.backend._stored_blob_stream(blob) as stored:
                    verified, count = sha256(), 0
                    while chunk := stored.read(min(1024 * 1024, stored_size + 1 - count)):
                        count += len(chunk)
                        verified.update(chunk)
                        if count > stored_size:
                            raise IntegrityError("Raw artifact exceeds physical size")
                if count != stored_size or verified.digest() != physical_hash.digest():
                    raise IntegrityError("Raw artifact failed integrity verification")
                self._insert(state, "blobs", blob)
                self._insert(state, "artifacts", {**spec, "blob_id": blob["id"],
                    "sha256": blob["sha256"], "size_bytes": size})
                return {"artifact_id": spec["id"]}
            return self._mutation("upload", [spec, checksum.hexdigest(), size], key, publish)

    def put_artifact(self, spec, content, *, key):
        limits = self.config.artifacts
        if (limits.chunk_enabled and isinstance(content, bytes)
                and len(content) <= min(limits.chunk_member_bytes, limits.max_upload_bytes)):
            receipt = self.chunks.put(spec, content, key=key)
            if receipt is not None:
                return receipt
        receipt = super().put_artifact(spec, content, key=key)
        if self.chunks.names is not None:
            self.chunks.names.add(ArtifactSpec.model_validate(spec).logical_name)
        return receipt

    def read_artifact(self, artifact_id):
        artifact = self.state['artifacts'].get(artifact_id)
        if artifact and self.chunks.blob and artifact['blob_id'] == self.chunks.blob['id'] and not artifact.get('storage_projection'):
            from .chunks import decode_member
            part = artifact['storage_slice']
            return decode_member(artifact, part, bytes(self.chunks.buffer[part['offset']:part['offset'] + part['stored_size_bytes']]))
        self.chunks.flush()
        return super().read_artifact(artifact_id)

    def _read_blob_range(self, blob, offset, length):
        return self.backend._read_blob_range(blob, offset, length)

    def _write_blob(self, blob, content):
        # Caller holds the catalog lock. Publish bytes before catalog references.
        if blob["state"] == "reserved":
            # A failed ingestion can reuse its unpublished bytes on retry.
            blob["object_key"] = f"{blob['owner_prefix']}/{blob['sha256']}"
            self.state["blobs"][blob["id"]]["object_key"] = blob["object_key"]
        return self.backend._publish_recording_blob(blob, content)

    def _read_blob(self, blob):
        return self.backend._read_blob(blob)

    def _delete_blob(self, blob):
        raise Conflict("Recording ingestion cannot delete objects")
