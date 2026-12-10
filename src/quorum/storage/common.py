"""Domain operations shared by transactional persistence implementations."""

import base64
import json
import time
from abc import abstractmethod
from copy import deepcopy
from hashlib import sha256
from uuid import UUID

from .analysis import ANALYSIS_TABLES, AnalysisStorage
from .base import StorageBackend
from .blob_codec import encode as encode_blob
from .blob_codec import prepare as prepare_blob
from .errors import (
    AccessDenied,
    Conflict,
    DependencyConflict,
    IntegrityError,
    InvalidQuery,
    NotFound,
    Unavailable,
)
from .explorer import ExplorerReads
from .models import (
    Analysis,
    Artifact,
    ArtifactSpec,
    Checkpoint,
    CommitBatch,
    DeletePlan,
    Episode,
    EventQuery,
    Experiment,
    MetricDefinition,
    MetricResult,
    ModelCall,
    Owner,
    Page,
    Receipt,
    Run,
    RunQuery,
    StateRecord,
    canonical,
    canonical_commit_hash,
    digest,
    now,
    uid,
    validate_artifact_bytes,
    validate_scientific_config,
)
from .references import pack_row, prune, unpack_rows
from .selection import RUN_TABLES, record_blockers, remove, select

TABLES = ("experiments", "episodes", "runs", "run_lineage", "run_commits", "events", "event_links",
          "model_calls", "checkpoints", "state_records", "metric_definitions", "metric_results",
          "analyses", "analysis_runs", "blobs", "artifacts", "artifact_dependencies", "operations",
          "upload_intents", "object_jobs", "commit_artifacts", "commit_model_calls", "schema_migrations", "record_payloads", *ANALYSIS_TABLES)
TERMINAL = {"completed", "failed", "cancelled", "incomplete"}
OWNER_TABLE = {"run": "runs", "experiment": "experiments", "analysis": "analyses"}


def empty_state(store_id=None):
    return {"meta": {"store_id": store_id or uid(), "schema_version": 1, "revision": 0},
            **{table: {} for table in TABLES}}


def data(model):
    return model.model_dump(mode="json", by_alias=True)


def require(state, table, id):
    try:
        return state[table][id]
    except KeyError:
        raise NotFound(f"{table} record not found") from None


class TransactionalBackend(AnalysisStorage, ExplorerReads, StorageBackend):
    @abstractmethod
    def _transaction(self, write=False): ...

    @abstractmethod
    def _write_blob(self, blob, content): ...

    @abstractmethod
    def _read_blob(self, blob): ...

    @abstractmethod
    def _delete_blob(self, blob): ...

    def _researcher(self):
        if self.access.role != "researcher":
            raise AccessDenied("Researcher access required")

    def _visible(self, row):
        access = row.get("access_class", "researcher-only")
        return (self.access.role == "researcher" or access == "public"
                or access == "monitor-visible" and self.access.role == "monitor"
                or access == "agent-private" and self.access.role == "agent"
                and row.get("subject_id", row.get("actor_id")) == self.access.subject_id
                and self.access.subject_id is not None)

    def _metadata(self, metadata):
        if len(canonical(metadata)) > self.config.metadata_max_bytes:
            raise ValueError("Metadata exceeds configured size")
        types = {"str": str, "int": int, "float": float, "bool": bool}
        for namespace, fields in metadata.items():
            schema = self.config.metadata_namespaces.get(namespace)
            if schema is None or not isinstance(fields, dict):
                raise ValueError("Unregistered metadata namespace")
            for name, value in fields.items():
                if name not in schema or type(value) is not types[schema[name]]:
                    raise ValueError("Invalid metadata field or type")

    def _find_operation(self, state, key):
        return next((op for op in state["operations"].values() if op["key"] == key), None)

    def _request_hash(self, value):
        return digest(value)

    def _commit_hash(self, request):
        return canonical_commit_hash(request)

    def _mutation(self, kind, request, key, change, *, transaction=None):
        self._researcher()
        if not isinstance(key, str) or not key or len(key) > 200:
            raise ValueError("Provide a stable idempotency key of 1-200 characters")
        fingerprint = self._request_hash({"kind": kind, "request": request})
        with (transaction() if transaction else self._transaction(write=True)) as state:
            existing = self._find_operation(state, key)
            if existing:
                if existing["request_hash"] != fingerprint:
                    raise Conflict("Idempotency key reused with different content")
                return Receipt(operation_id=existing["id"], state=existing["state"], result=deepcopy(existing["result"]))
            operation = {"id": uid(), "key": key, "kind": kind, "request_hash": fingerprint,
                         "state": "succeeded", "result": {}, "created_at": now()}
            state["operations"][operation["id"]] = operation
            operation["result"] = change(state, operation) or {}
            receipt = Receipt(operation_id=operation["id"], state=operation["state"], result=deepcopy(operation["result"]))
        return receipt

    def _import_transaction(self, key):
        return self._transaction(write=True)

    def _prepare_import(self, state, tables):
        pass

    def _import_records(self, state, tables):
        from .bundle import equivalent, validate_graph, validate_identities
        for table, rows in tables.items():
            for identity, row in rows.items():
                if identity in state[table]:
                    if not equivalent(table, state[table][identity], row):
                        raise Conflict("Concurrent import identity conflict")
                else:
                    state[table][identity] = deepcopy(row)
        validate_graph({**tables, "blobs": {a["blob_id"]: state["blobs"][a["blob_id"]]
                                           for a in tables["artifacts"].values()}})
        validate_identities(state)

    def _insert(self, state, table, row):
        if row["id"] in state[table]:
            raise Conflict("Record ID already exists")
        state[table][row["id"]] = pack_row(state, table, row)

    def _owner(self, state, owner):
        row = require(state, OWNER_TABLE[owner["kind"]], owner["id"])
        if row.get("status") == "deleting" or row.get("deleting"):
            raise Conflict("Owner is being deleted")
        return row

    def _run(self, state, run_id, revision=None, active=False):
        row = require(state, "runs", run_id)
        if (active or revision is not None) and row.get("recording_pending") and not getattr(self, "_recording_projection", False):
            raise Conflict("Run has a pending raw recording")
        if row["status"] == "deleting" or active and row["status"] in TERMINAL:
            raise Conflict("Run does not accept writes")
        if revision is not None and row["revision"] != revision:
            raise Conflict("Run revision changed")
        return row

    def _artifact(self, state, id, run_id=None):
        artifact = require(state, "artifacts", id)
        self._owner(state, artifact["owner"])
        if run_id is not None and artifact["owner"] != {"kind": "run", "id": run_id}:
            raise DependencyConflict("Artifact must belong to the same run")
        if require(state, "blobs", artifact["blob_id"])["state"] != "ready":
            raise IntegrityError("Artifact bytes are not ready")
        return artifact

    def create_experiment(self, experiment, *, key):
        row = data(Experiment.model_validate(experiment))
        validate_scientific_config(row["config_json"])
        self._metadata(row["metadata_json"])
        row["config_hash"] = digest(row["config_json"])
        def change(state, op):
            if any((r["name"], r["version"]) == (row["name"], row["version"]) for r in state["experiments"].values()):
                raise Conflict("Experiment version already exists")
            self._insert(state, "experiments", row)
            return {"id": row["id"]}
        return self._mutation("create_experiment", row, key, change)

    def create_episode(self, episode, *, key):
        row = data(Episode.model_validate(episode))
        self._metadata(row["metadata_json"])
        def change(state, op):
            self._owner(state, {"kind": "experiment", "id": row["experiment_id"]})
            if any((r["experiment_id"], r["episode_key"]) == (row["experiment_id"], row["episode_key"]) for r in state["episodes"].values()):
                raise Conflict("Episode key already exists")
            self._insert(state, "episodes", row)
            return {"id": row["id"]}
        return self._mutation("create_episode", row, key, change)

    def _new_run(self, state, row):
        if row.get("recording_pending"):
            raise Conflict("New runs cannot have pending recordings")
        validate_scientific_config(row["config_json"])
        self._owner(state, {"kind": "experiment", "id": row["experiment_id"]})
        episode = require(state, "episodes", row["episode_id"])
        if episode["experiment_id"] != row["experiment_id"]:
            raise DependencyConflict("Episode belongs to another experiment")
        if row["status"] != "queued" or row["last_commit_seq"] or row["last_commit_hash"] or row["revision"] != 1:
            raise Conflict("New runs must start at an empty queued boundary")
        self._insert(state, "runs", {**row, "config_hash": digest(row["config_json"])})

    def create_run(self, run, *, key):
        row = data(Run.model_validate(run))
        self._metadata(row["metadata_json"])
        def change(state, op):
            self._new_run(state, row)
            return {"id": row["id"], "revision": 1}
        return self._mutation("create_run", row, key, change)

    def get_run(self, run_id):
        self._researcher()
        with self._transaction() as state:
            return deepcopy(self._run(state, run_id))

    def update_run_metadata(self, run_id, metadata, *, expected_revision, key):
        self._metadata(metadata)
        def change(state, op):
            run = self._run(state, run_id, expected_revision)
            run["metadata_json"] = deepcopy(metadata)
            run["revision"] += 1
            return {"revision": run["revision"]}
        return self._mutation("metadata", [run_id, metadata, expected_revision], key, change)

    def record_model_call(self, call, *, key):
        row = data(ModelCall.model_validate(call))
        def change(state, op):
            self._run(state, row["run_id"], active=True)
            for field in ("request_artifact_id", "response_artifact_id"):
                if row[field]:
                    self._artifact(state, row[field], row["run_id"])
            identity = ("run_id", "actor_id", "decision_index", "purpose", "attempt")
            if any(all(r[f] == row[f] for f in identity) for r in state["model_calls"].values()):
                raise Conflict("Model attempt already recorded")
            self._insert(state, "model_calls", row)
            return {"id": row["id"]}
        return self._mutation("model_call", row, key, change)

    def commit_transition(self, batch, *, key):
        batch = CommitBatch.model_validate(batch)
        request = data(batch)
        def change(state, op):
            run = self._run(state, batch.run_id, batch.expected_revision, active=True)
            if batch.seq != run["last_commit_seq"] + 1 or batch.previous_hash != run["last_commit_hash"]:
                raise Conflict("Commit is not the next recorded boundary")
            for id in batch.artifact_ids:
                self._artifact(state, id, batch.run_id)
            for id in batch.model_call_ids:
                if require(state, "model_calls", id)["run_id"] != batch.run_id:
                    raise DependencyConflict("Model call belongs to another run")
            record = {**request, "id": uid(), "operation_id": op["id"]}
            # IDs/timestamps of storage envelopes do not change scientific hashes.
            record["record_hash"] = self._commit_hash(request)
            self._insert(state, "run_commits", record)
            seq, previous_order = self._event_position(state, batch.run_id)
            for event in batch.events:
                row = data(event)
                if (row["sim_time_us"], row["phase"]) < previous_order:
                    raise Conflict("Events must preserve simulation order")
                previous_order = row["sim_time_us"], row["phase"]
                if row["payload_artifact_id"]:
                    self._artifact(state, row["payload_artifact_id"], batch.run_id)
                seq += 1
                row.update(run_id=batch.run_id, commit_seq=batch.seq, seq=seq)
                self._insert(state, "events", row)
                for source in row["source_event_ids"]:
                    target = require(state, "events", source)
                    if target["run_id"] != batch.run_id or target["seq"] >= seq:
                        raise DependencyConflict("Event sources must precede their target in the same run")
                    id = uid()
                    state["event_links"][id] = {"id": id, "run_id": batch.run_id, "source_event_id": source, "target_event_id": row["id"]}
            for table, ids, field in [("commit_artifacts", batch.artifact_ids, "artifact_id"),
                                      ("commit_model_calls", batch.model_call_ids, "model_call_id")]:
                for id in set(ids):
                    binding = uid()
                    state[table][binding] = {"id": binding, "run_id": batch.run_id, "commit_id": record["id"], field: id}
            run.update(last_commit_seq=batch.seq, last_commit_hash=record["record_hash"],
                       revision=run["revision"] + 1, status="running", started_at=run["started_at"] or now())
            return {"seq": batch.seq, "record_hash": record["record_hash"], "revision": run["revision"]}
        return self._mutation("commit", request, key, change)

    def _event_position(self, state, run_id):
        events = [r for r in state["events"].values() if r["run_id"] == run_id]
        return (max((r["seq"] for r in events), default=0),
                max(((r["sim_time_us"], r["phase"]) for r in events), default=(0, 0)))

    def _commit(self, state, run_id, seq):
        for row in state["run_commits"].values():
            if row["run_id"] == run_id and row["seq"] == seq:
                return row
        raise NotFound("Commit boundary not found")

    def register_metric_definition(self, definition, *, key):
        row = data(MetricDefinition.model_validate(definition))
        def change(state, op):
            existing = state["metric_definitions"].get(row["id"])
            # Transfers preserve definitions, but not their original registration receipts.
            if existing and all(existing[f] == value for f, value in row.items() if f != "created_at"):
                return {"id": row["id"]}
            identity = ("namespace", "name", "version", "code_hash")
            if any(all(r[f] == row[f] for f in identity) for r in state["metric_definitions"].values()):
                raise Conflict("Metric definition already exists")
            self._insert(state, "metric_definitions", row)
            return {"id": row["id"]}
        return self._mutation("metric_definition", row, key, change)

    def finalize_run(self, run_id, status, *, expected_revision, key, metrics=(), required_artifacts=()):
        if status not in TERMINAL:
            raise ValueError("Invalid terminal status")
        rows = [data(MetricResult.model_validate(m)) for m in metrics]
        def change(state, op):
            run = self._run(state, run_id, expected_revision, active=True)
            if status == "completed" and not run["last_commit_seq"]:
                raise Conflict("Completed runs require a recorded boundary")
            keys = set()
            for row in rows:
                if row["run_id"] != run_id or row["metric_key"] in keys:
                    raise Conflict("Invalid or duplicate run metric")
                keys.add(row["metric_key"])
                require(state, "metric_definitions", row["definition_id"])
                self._commit(state, run_id, row["source_commit_seq"])
                if row["series_artifact_id"]:
                    self._artifact(state, row["series_artifact_id"], run_id)
                self._insert(state, "metric_results", row)
            for id in required_artifacts:
                self._artifact(state, id, run_id)
            run.update(status=status, revision=run["revision"] + 1, finished_at=now())
            return {"revision": run["revision"], "status": status}
        return self._mutation("finalize", [run_id, status, expected_revision, rows, list(required_artifacts)], key, change)

    def put_artifact(self, spec, content, *, key):
        self._researcher()
        spec = data(ArtifactSpec.model_validate(spec))
        if not isinstance(content, bytes):
            raise ValueError("Upload must be bytes")
        if len(content) > self.config.artifacts.max_upload_bytes:
            raise ValueError(f"Artifact {spec['logical_name']} is {len(content)} bytes; "
                             f"upload limit is {self.config.artifacts.max_upload_bytes} bytes")
        validate_artifact_bytes(spec, content)
        checksum = sha256(content).hexdigest()
        physical, encoded = prepare_blob(content)
        request = [spec, checksum, len(content)]
        def reserve(state, op):
            self._owner(state, spec["owner"])
            if spec["id"] in state["artifacts"] or any(a["owner"] == spec["owner"] and a["logical_name"] == spec["logical_name"] for a in state["artifacts"].values()):
                raise Conflict("Artifact identity or logical name already exists")
            for id in spec["dependencies"]:
                self._artifact(state, id)
            from .ownership import blob_location, check_dependencies
            location = blob_location(state, spec["owner"])
            check_dependencies(state, spec["owner"], spec["dependencies"])
            blob = next(iter(select(state, "blobs", {"sha256": {checksum}, "state": {"ready"},
                "owner_prefix": {location["owner_prefix"]}})), None)
            if blob is None:
                id = uid()
                blob = {**location, "id": id, "sha256": checksum, "size_bytes": len(content), "state": "reserved",
                        "object_key": f"{location['owner_prefix']}/{id}/{checksum}", "version_id": None, "created_at": now(), **physical}
                state["blobs"][id] = blob
            intent = {"id": uid(), "operation_id": op["id"], "blob_id": blob["id"], "spec": spec,
                      "state": "pending", "started_at": time.time()}
            state["upload_intents"][intent["id"]] = intent
            op["state"] = "pending"
            return {"artifact_id": spec["id"], "intent_id": intent["id"], "blob_id": blob["id"]}
        receipt = self._mutation("upload", request, key, reserve)
        if receipt.state == "succeeded":
            return receipt
        if receipt.state != "pending":
            raise Conflict("Upload operation no longer accepts publication")
        with self._transaction() as state:
            blob = deepcopy(require(state, "blobs", receipt.result["blob_id"]))
        stored = encoded if blob.get("encoding", "identity") == physical["encoding"] else encode_blob(content, blob.get("encoding", "identity"))
        version = self._write_blob(blob, stored)
        actual = self._read_blob({**blob, "version_id": version})
        if len(actual) != len(content) or sha256(actual).hexdigest() != checksum:
            raise IntegrityError("Uploaded bytes failed integrity verification")
        with self._transaction(write=True) as state:
            op = require(state, "operations", receipt.operation_id)
            intent = require(state, "upload_intents", receipt.result["intent_id"])
            if op["state"] == "succeeded":
                return Receipt(operation_id=op["id"], result=deepcopy(op["result"]))
            if op["state"] != "pending" or intent["state"] != "pending":
                raise Conflict("Upload was fenced before publication")
            self._owner(state, spec["owner"])
            for id in spec["dependencies"]:
                self._artifact(state, id)
            if any(a["owner"] == spec["owner"] and a["logical_name"] == spec["logical_name"] for a in state["artifacts"].values()):
                raise Conflict("Artifact name was concurrently published")
            current = require(state, "blobs", blob["id"])
            if current["state"] not in {"reserved", "ready"}:
                raise Conflict("Blob is being deleted")
            current.update(state="ready", version_id=version)
            self._insert(state, "artifacts", {**spec, "blob_id": blob["id"], "sha256": checksum, "size_bytes": len(content)})
            for dependency in set(spec["dependencies"]):
                id = uid()
                state["artifact_dependencies"][id] = {"id": id, "artifact_id": spec["id"], "required_artifact_id": dependency}
            intent["state"] = "succeeded"
            op.update(state="succeeded", result={"artifact_id": spec["id"]})
        return Receipt(operation_id=receipt.operation_id, result={"artifact_id": spec["id"]})

    def put_artifact_view(self, spec, source_id, offset, size_bytes, checksum, *, key):
        """Publish an exact byte window of existing evidence without duplicating bytes."""
        self._researcher()
        spec = data(ArtifactSpec.model_validate(spec))
        content = self.read_artifact(source_id)
        if (type(offset) is not int or type(size_bytes) is not int or offset < 0 or size_bytes < 0
                or offset + size_bytes > len(content) or size_bytes > self.config.artifacts.max_upload_bytes
                or sha256(content[offset:offset + size_bytes]).hexdigest() != checksum):
            raise IntegrityError("Artifact view differs from its source")
        validate_artifact_bytes(spec, content[offset:offset + size_bytes])
        def publish(state, op):
            self._owner(state, spec["owner"])
            source = self._artifact(state, source_id)
            if (source["owner"] != spec["owner"] or source["access_class"] != spec["access_class"]
                    or source.get("subject_id") != spec.get("subject_id") or source.get("storage_projection")):
                raise Conflict("Artifact view requires an unprojected source with the same owner and access")
            if select(state, "artifacts", {"owner.id": {spec["owner"]["id"]}, "logical_name": {spec["logical_name"]}}):
                raise Conflict("Artifact logical name already exists")
            from .ownership import check_dependencies
            check_dependencies(state, spec["owner"], spec["dependencies"])
            row = {**spec, "blob_id": source["blob_id"], "sha256": checksum, "size_bytes": size_bytes,
                "storage_projection": {"offset": offset, "source_size_bytes": source["size_bytes"],
                                       "source_sha256": source["sha256"]}}
            if source.get("storage_slice") is not None:
                row["storage_slice"] = deepcopy(source["storage_slice"])
            self._insert(state, "artifacts", row)
            for dependency in spec["dependencies"]:
                identity = uid()
                self._insert(state, "artifact_dependencies", {"id": identity, "artifact_id": spec["id"],
                    "required_artifact_id": dependency})
            return {"artifact_id": spec["id"]}
        return self._mutation("artifact_view", [spec, source_id, offset, size_bytes, checksum], key, publish)

    def get_artifact(self, artifact_id):
        with self._transaction() as state:
            row = self._artifact(state, artifact_id)
            if not self._visible(row):
                raise AccessDenied("Artifact access denied")
            return Artifact.model_validate(deepcopy(row))

    def read_artifact(self, artifact_id):
        with self._transaction() as state:
            artifact = deepcopy(self._artifact(state, artifact_id))
            if not self._visible(artifact):
                raise AccessDenied("Artifact access denied")
            blob = deepcopy(require(state, "blobs", artifact["blob_id"]))
        projection = artifact.get('storage_projection')
        physical = ({**artifact, 'sha256': projection['source_sha256'], 'size_bytes': projection['source_size_bytes']}
                    if projection else artifact)
        if artifact.get("storage_slice") is not None:
            from .chunks import decode_member, member_slice
            part = member_slice(artifact, blob)
            content = decode_member(physical, part, self._read_blob_range(blob, part['offset'], part['stored_size_bytes']))
        else:
            content = self._read_blob(blob)
        if projection:
            if len(content) != physical['size_bytes'] or sha256(content).hexdigest() != physical['sha256']:
                raise IntegrityError("Artifact projection source is corrupt")
            start = projection['offset']
            content = content[start:start + artifact['size_bytes']]
        if len(content) != artifact["size_bytes"] or sha256(content).hexdigest() != artifact["sha256"]:
            raise IntegrityError("Stored artifact is corrupt")
        return content

    def _read_blob_range(self, blob, offset, length):
        return self._read_blob(blob)[offset:offset + length]

    def list_artifacts(self, owner):
        owner = data(Owner.model_validate(owner))
        with self._transaction() as state:
            self._owner(state, owner)
            return [Artifact.model_validate(deepcopy(a)) for a in select(state, "artifacts",
                {"owner.kind": {owner["kind"]}, "owner.id": {owner["id"]}}) if self._visible(a)]

    def get_record_payloads(self, ids):
        self._researcher()
        if len(ids) > self.config.query.max_page_size:
            raise InvalidQuery("Too many record payloads")
        with self._transaction() as state:
            table = state["record_payloads"]
            rows = table.read_ids(ids) if hasattr(table, "read_ids") else [require(state, "record_payloads", key) for key in ids]
            if {row["id"] for row in rows} != set(ids):
                raise IntegrityError("Missing record payload")
            if any(digest(row["payload"]) != row["sha256"] for row in rows):
                raise IntegrityError("Record payload checksum differs")
            return deepcopy(rows)

    def list_runs(self, query):
        self._researcher()
        query = RunQuery.model_validate(query)
        allowed = {"experiment_id", "episode_id", "status", "arm", "config_hash", "scenario", "scenario_version", "campaign_kind", "split", "template_id"}
        if set(query.filters) - allowed or query.limit > self.config.query.max_page_size:
            raise InvalidQuery("Unsupported filter or page size")
        with self._transaction() as state:
            if len(state["runs"]) > self.config.file.max_scan_records:
                raise InvalidQuery("Query exceeds scan budget; narrow the store or configure a larger budget")
            query_hash = digest({k: v for k, v in data(query).items() if k != "cursor"})
            offset = 0
            if query.cursor:
                try:
                    if len(query.cursor) > 2048:
                        raise ValueError()
                    cursor = json.loads(base64.urlsafe_b64decode(query.cursor))
                    if cursor[:3] != [state["meta"]["store_id"], state["meta"]["revision"], query_hash]:
                        raise Conflict("Cursor expired or belongs to a different query/store")
                    offset = cursor[3]
                    if type(offset) is not int or offset < 0:
                        raise ValueError()
                except (ValueError, TypeError, IndexError):
                    raise InvalidQuery("Invalid cursor") from None
            rows = []
            for run in state["runs"].values():
                if run["status"] == "deleting":
                    continue
                episode = require(state, "episodes", run["episode_id"])
                experiment = require(state, "experiments", run["experiment_id"])
                searchable = {**experiment, **episode, **run}
                if all(searchable.get(k) == v for k, v in query.filters.items()):
                    rows.append(run)
            rows.sort(key=lambda r: (r[query.sort], r["id"]), reverse=query.descending)
            selected = deepcopy(rows[offset:offset + query.limit])
            cursor = None
            if offset + query.limit < len(rows):
                cursor = base64.urlsafe_b64encode(canonical([state["meta"]["store_id"], state["meta"]["revision"], query_hash, offset + query.limit])).decode()
            return Page(items=selected, next_cursor=cursor)

    def read_events(self, query):
        query = EventQuery.model_validate(query)
        if query.limit > self.config.query.max_event_range:
            raise InvalidQuery("Event range exceeds configured limit")
        with self._transaction() as state:
            self._run(state, query.run_id)
            rows = [e for e in state["events"].values() if e["run_id"] == query.run_id]
            high = max((e["seq"] for e in rows), default=0)
            high = min(high, query.through_seq) if query.through_seq is not None else high
            rows = [e for e in rows if query.after_seq < e["seq"] <= high and query.start_us <= e["sim_time_us"]
                    and (query.end_us is None or e["sim_time_us"] <= query.end_us)
                    and all(getattr(query, f) is None or getattr(query, f) == e[f] for f in ("actor_id", "space_id", "type"))
                    and self._visible(e)]
            rows.sort(key=lambda e: e["seq"])
            return Page(items=unpack_rows(state, "events", rows[:query.limit]), high_water=high)

    def _run_rows(self, table, run_id, *, restricted=True):
        if restricted:
            self._researcher()
        with self._transaction() as state:
            self._run(state, run_id)
            rows = [r for r in state[table].values() if r["run_id"] == run_id and (restricted or self._visible(r))]
            if len(rows) > self.config.query.max_event_range:
                raise InvalidQuery("Result exceeds configured range limit")
            return unpack_rows(state, table, sorted(rows, key=lambda r: (r.get("seq", r.get("sim_time_us", 0)), r["id"])))

    def read_state(self, run_id):
        return self._run_rows("state_records", run_id, restricted=False)

    def read_metrics(self, run_id):
        return self._run_rows("metric_results", run_id)

    def read_model_calls(self, run_id):
        return self._run_rows("model_calls", run_id)

    def read_commits(self, run_id):
        return self._run_rows("run_commits", run_id)

    def list_checkpoints(self, run_id):
        return self._run_rows("checkpoints", run_id)

    def register_checkpoint(self, checkpoint, *, key):
        row = data(Checkpoint.model_validate(checkpoint))
        def change(state, op):
            run = self._run(state, row["run_id"])
            if not run["capabilities_json"].get("checkpoint", False):
                from .errors import UnsupportedCapability
                raise UnsupportedCapability("Engine has not declared checkpoint support")
            commit = self._commit(state, row["run_id"], row["commit_seq"])
            if commit["state_hash"] != row["state_hash"] or commit["sim_time_us"] != row["sim_time_us"]:
                raise Conflict("Checkpoint does not match its committed boundary")
            manifest = self._artifact(state, row["manifest_artifact_id"], row["run_id"])
            if manifest["kind"] != "checkpoint_manifest":
                raise DependencyConflict("Checkpoint requires a validated checkpoint manifest")
            self._insert(state, "checkpoints", row)
            return {"id": row["id"]}
        return self._mutation("checkpoint", row, key, change)

    def record_state(self, record, *, key):
        row = data(StateRecord.model_validate(record))
        def change(state, op):
            self._run(state, row["run_id"])
            self._commit(state, row["run_id"], row["commit_seq"])
            self._artifact(state, row["artifact_id"], row["run_id"])
            if row["base_state_id"]:
                base = require(state, "state_records", row["base_state_id"])
                if base["run_id"] != row["run_id"] or base["commit_seq"] > row["commit_seq"]:
                    raise DependencyConflict("Invalid delta base")
            self._insert(state, "state_records", row)
            return {"id": row["id"]}
        return self._mutation("state", row, key, change)

    def create_child_run(self, run, checkpoint_id, changes, *, key):
        row = data(Run.model_validate(run))
        self._metadata(row["metadata_json"])
        def change(state, op):
            checkpoint = require(state, "checkpoints", checkpoint_id)
            parent = self._run(state, checkpoint["run_id"])
            if checkpoint["completeness"] != "complete" or not checkpoint["capabilities_json"].get("fork", False):
                from .errors import UnsupportedCapability
                raise UnsupportedCapability("Checkpoint is not restorable/forkable")
            if row["episode_id"] != parent["episode_id"]:
                raise DependencyConflict("Branches must remain in the parent episode")
            self._new_run(state, row)
            state["run_lineage"][row["id"]] = {"id": row["id"], "child_run_id": row["id"], "parent_run_id": parent["id"],
                "checkpoint_id": checkpoint_id, "inherited_through_seq": checkpoint["commit_seq"], "changes_json": deepcopy(changes),
                "changes_hash": digest(changes), "mode": row["execution_mode"]}
            return {"id": row["id"], "revision": 1}
        return self._mutation("branch", [row, checkpoint_id, changes], key, change)

    def get_lineage(self, run_id):
        self._researcher()
        with self._transaction() as state:
            self._run(state, run_id)
            rows = []
            while run_id in state["run_lineage"]:
                row = state["run_lineage"][run_id]
                rows.append(deepcopy(row))
                run_id = row["parent_run_id"]
            return rows

    def save_analysis(self, analysis, *, key):
        row = data(Analysis.model_validate(analysis))
        self._metadata(row["metadata_json"])
        def change(state, op):
            self._insert(state, "analyses", row)
            for run_id, seq in row["inputs"].items():
                self._run(state, run_id)
                commit = self._commit(state, run_id, seq)
                id = uid()
                state["analysis_runs"][id] = {"id": id, "analysis_id": row["id"], "run_id": run_id,
                                             "commit_id": commit["id"], "source_commit_hash": commit["record_hash"]}
            return {"id": row["id"]}
        return self._mutation("analysis", row, key, change)

    def get_analysis(self, analysis_id):
        self._researcher()
        with self._transaction() as state:
            return deepcopy(require(state, "analyses", analysis_id))

    def _owned_artifacts(self, state, runs, experiments, analyses):
        return [row for kind, ids in (("run", runs), ("experiment", experiments), ("analysis", analyses))
                for row in select(state, "artifacts", {"owner.kind": {kind}, "owner.id": ids})]

    def _queue_experiment_delete(self, state, plan, operation):
        return False

    def _prune_records(self, state):
        prune(state)

    def plan_delete(self, *, run_id=None, run_ids=None, experiment_id=None, experiment_ids=None, artifact_id=None, subtree=False, include_analyses=False):
        self._researcher()
        if sum(v is not None for v in (run_id, run_ids, experiment_id, experiment_ids, artifact_id)) != 1 or run_ids == [] or experiment_ids == []:
            raise ValueError("Select exactly one deletion root")
        with self._transaction() as state:
            runs, experiments, artifacts, analyses, blockers = set(), set(), set(), set(), set()
            for id in ([experiment_id] if experiment_id else experiment_ids or []):
                require(state, "experiments", id)
                experiments.add(id)
            runs.update(r["id"] for r in select(state, "runs", {"experiment_id": experiments}))
            if run_id:
                require(state, "runs", run_id)
                runs.add(run_id)
            for id in run_ids or []:
                require(state, "runs", id)
                runs.add(id)
            if artifact_id:
                require(state, "artifacts", artifact_id)
                artifacts.add(artifact_id)
            while True:
                children = {r["child_run_id"] for r in select(state, "run_lineage", {"parent_run_id": runs})} - runs
                if not children:
                    break
                if not subtree:
                    blockers.update(f"child:{id}" for id in children)
                    break
                runs.update(children)
            for row in select(state, "analysis_runs", {"run_id": runs}):
                if row["run_id"] in runs:
                    if include_analyses:
                        analyses.add(row["analysis_id"])
                    else:
                        blockers.add(f"analysis:{row['analysis_id']}")
            for artifact in self._owned_artifacts(state, runs, experiments, analyses):
                owner = artifact["owner"]
                if owner["id"] in {"run": runs, "experiment": experiments, "analysis": analyses}[owner["kind"]]:
                    artifacts.add(artifact["id"])
            for row in select(state, "artifact_dependencies", {"required_artifact_id": artifacts}):
                if row["required_artifact_id"] in artifacts and row["artifact_id"] not in artifacts:
                    blockers.add(f"artifact:{row['artifact_id']}")
            blockers.update(record_blockers(state, runs, artifacts))
            values = dict(store_id=state["meta"]["store_id"], revision=state["meta"]["revision"],
                          runs=sorted(runs), experiments=sorted(experiments), analyses=sorted(analyses),
                          artifacts=sorted(artifacts), blockers=sorted(blockers))
            return DeletePlan(**values, fingerprint=digest(values))

    def delete(self, plan, *, key, _selector=None):
        plan = DeletePlan.model_validate(plan)
        values = data(plan)
        if digest({k: v for k, v in values.items() if k != "fingerprint"}) != plan.fingerprint:
            raise Conflict("Invalid deletion plan")
        def change(state, op):
            if plan.store_id != state["meta"]["store_id"] or plan.revision != state["meta"]["revision"]:
                raise Conflict("Deletion plan expired; regenerate it")
            if any(require(state, "runs", id).get("recording_pending") for id in plan.runs):
                raise Conflict("Ingest or recover pending raw recordings before deleting runs")
            op["selector"] = _selector
            if plan.blockers:
                raise DependencyConflict("Deletion has surviving dependants")
            # Plans are caller-visible data, not authority to bypass reference checks.
            for table, ids in [("runs", plan.runs), ("experiments", plan.experiments),
                               ("analyses", plan.analyses), ("artifacts", plan.artifacts)]:
                if set(ids) - {row["id"] for row in select(state, table, {"id": ids}, fields=("id",))}:
                    raise NotFound(f"Unknown {table} in deletion plan")
            if any(r["experiment_id"] in plan.experiments and r["id"] not in plan.runs for r in select(state, "runs", {"experiment_id": plan.experiments})):
                raise DependencyConflict("Experiment deletion omitted runs")
            if any(r["parent_run_id"] in plan.runs and r["child_run_id"] not in plan.runs for r in select(state, "run_lineage", {"parent_run_id": plan.runs})):
                raise DependencyConflict("Surviving child run")
            if any(r["run_id"] in plan.runs and r["analysis_id"] not in plan.analyses for r in select(state, "analysis_runs", {"run_id": plan.runs})):
                raise DependencyConflict("Surviving analysis")
            selected = {"run": set(plan.runs), "experiment": set(plan.experiments), "analysis": set(plan.analyses)}
            artifact_ids = set(plan.artifacts)
            if any(a["owner"]["id"] in selected[a["owner"]["kind"]] and a["id"] not in artifact_ids for a in self._owned_artifacts(state, plan.runs, plan.experiments, plan.analyses)):
                raise DependencyConflict("Deletion omitted owned artifacts")
            if any(d["required_artifact_id"] in artifact_ids and d["artifact_id"] not in artifact_ids for d in select(state, "artifact_dependencies", {"required_artifact_id": artifact_ids})):
                raise DependencyConflict("Surviving artifact dependency")
            if record_blockers(state, plan.runs, plan.artifacts):
                raise DependencyConflict("Surviving record references an artifact")
            for run_id in plan.runs:
                require(state, "runs", run_id)["status"] = "deleting"
            for experiment_id in plan.experiments:
                require(state, "experiments", experiment_id)["deleting"] = True
            targets = {"run": set(plan.runs), "experiment": set(plan.experiments), "analysis": set(plan.analyses)}
            intents = select(state, "upload_intents", {"spec.owner.id": set().union(*targets.values()), "state": {"pending", "cancelled"}})
            for intent in intents:
                owner = intent["spec"]["owner"]
                if intent["state"] == "pending" and owner["id"] in targets[owner["kind"]]:
                    intent["state"] = "cancelled"
                    state["operations"][intent["operation_id"]]["state"] = "failed"
            if self._queue_experiment_delete(state, plan, op):
                op["state"] = "pending"
                return {"runs": plan.runs, "experiments": plan.experiments, "analyses": plan.analyses,
                    "artifacts": plan.artifacts, "database_cleanup": True, "remaining_runs": list(plan.runs),
                    "database_phase": "records", "database_batches": 0, "prefixes": list(plan.experiments)}
            blobs = {row["blob_id"] for row in select(state, "artifacts", {"id": plan.artifacts},
                                                    fields=("id", "blob_id"))}
            blobs.update(i["blob_id"] for i in intents if i["state"] == "cancelled"
                         and i["spec"]["owner"]["id"] in targets[i["spec"]["owner"]["kind"]])
            remove(state, "artifacts", {"id": plan.artifacts})
            for table in RUN_TABLES:
                remove(state, table, {"run_id": plan.runs})
            remove(state, "run_lineage", {"child_run_id": plan.runs})
            remove(state, "analysis_runs", {"analysis_id": plan.analyses})
            remove(state, "analyses", {"id": plan.analyses})
            remove(state, "artifact_dependencies", {"artifact_id": plan.artifacts})
            self._prune_records(state)
            referenced = {r["blob_id"] for r in select(state, "artifacts", {"blob_id": blobs}, fields=("id", "blob_id"))}
            pending = {blob_id: uid() for blob_id in blobs - referenced}
            # Avoid one SQL read and a growing local-table scan per object.
            for table, ids in (("blobs", pending), ("object_jobs", pending.values())):
                if hasattr(state[table], "prefetch"):
                    state[table].prefetch(ids)
            for blob_id, job_id in pending.items():
                blob = require(state, "blobs", blob_id)
                blob["state"] = "delete_pending"
                state["object_jobs"][job_id] = {"id": job_id, "blob_id": blob_id, "operation_id": op["id"],
                    "state": "pending", "attempts": 0, "next_attempt_at": 0, "last_error": None}
            op["state"] = "pending"
            return {"runs": plan.runs, "experiments": plan.experiments, "analyses": plan.analyses, "artifacts": plan.artifacts, "prefixes": list(plan.experiments)}
        return self._mutation("delete", [values, _selector], key, change)

    def _delete_root(self, selector, id, key, **options):
        self._researcher()
        selection = {"selector": selector, "id": id, "options": options}
        with self._transaction() as state:
            op = self._find_operation(state, key)
            if op is not None:
                if op["kind"] != "delete" or op.get("selector") != selection:
                    raise Conflict("Idempotency key belongs to a different operation")
                return Receipt(operation_id=op["id"], state=op["state"], result=deepcopy(op["result"]))
        return self.delete(self.plan_delete(**{selector: id}, **options), key=key, _selector=selection)

    def delete_run(self, run_id, *, key, subtree=False, include_analyses=False):
        return self._delete_root("run_id", run_id, key, subtree=subtree, include_analyses=include_analyses)

    def delete_experiment(self, experiment_id, *, key, include_analyses=False):
        return self._delete_root("experiment_id", experiment_id, key, subtree=True, include_analyses=include_analyses)

    def delete_artifact(self, artifact_id, *, key):
        return self._delete_root("artifact_id", artifact_id, key)

    def get_operation(self, key):
        self._researcher()
        with self._transaction() as state:
            try:
                UUID(key)
                op = state["operations"].get(key)
            except ValueError:
                op = None
            op = op or self._find_operation(state, key)
            if op is None:
                raise NotFound("Operation not found")
            return Receipt(operation_id=op["id"], state=op["state"], result=deepcopy(op["result"]))

    def deletion_progress(self, operation_id=None):
        self._researcher()
        with self._transaction() as state:
            criteria = {"kind": {"delete", "maintenance_delete"}}
            criteria.update({"id": {operation_id}} if operation_id else {"state": {"pending"}})
            operations = select(state, "operations", criteria)
            if operation_id and not operations:
                raise NotFound("Deletion operation not found")
            result = []
            for op in operations:
                jobs = select(state, "object_jobs", {"operation_id": {op["id"]}})
                done = sum(j["state"] == "succeeded" for j in jobs)
                retrying = sum(j["state"] != "succeeded" and j.get("last_error") is not None for j in jobs)
                result.append({"operation_id": op["id"], "state": op["state"], "result": deepcopy(op["result"]),
                               "completed_objects": done, "total_objects": len(jobs), "retrying_objects": retrying,
                               "database_batches": op["result"].get("database_batches", 0),
                               "phase": "database" if op["result"].get("database_cleanup") else "prefix" if op["result"].get("prefixes") and done == len(jobs) else "complete" if op["state"] == "succeeded" else "retrying" if retrying else "cleaning"})
            return result

    def deletion_blockers(self, run_ids):
        self._researcher()
        with self._transaction() as state:
            return [(f"recording_pending:{r['id']} ({r.get('recording_error') or 'Evidence is still recording or awaiting recovery on its execution host.'})"
                     if r.get("recording_pending") or r.get("recording_error") else f"active:{r['id']}")
                    for r in select(state, "runs", {"id": run_ids})
                    if r["status"] in {"queued", "running", "deleting"} or r.get("recording_pending") or r.get("recording_error")]

    def _delete_experiment_prefix(self, experiment_id):
        raise NotImplementedError

    def _process_prefix_cleanup(self):
        with self._transaction() as state:
            ready = []
            for op in select(state, "operations", {"kind": {"delete"}, "state": {"pending"}}):
                prefixes = op["result"].get("prefixes", [])
                if prefixes and not op["result"].get("database_cleanup") and not select(state, "object_jobs",
                        {"operation_id": {op["id"]}}, exclude={"state": {"succeeded"}}, fields=("id",)):
                    ready.append((op["id"], prefixes[0]))
        for identity, experiment in ready:
            try:
                done = self._delete_experiment_prefix(experiment)
            except (OSError, Unavailable):
                continue  # Durable prefix remains queued for the next maintenance tick.
            if done:
                with self._transaction(write=True) as state:
                    prefixes = state["operations"][identity]["result"]["prefixes"]
                    if experiment in prefixes:
                        prefixes.remove(experiment)

    def process_pending_operations(self, *, limit=None):
        self._researcher()
        with self._transaction() as state:
            jobs = deepcopy([j for j in select(state, "object_jobs", {"state": {"pending"}})
                             if j["next_attempt_at"] <= time.time()])[:limit]
            pending = select(state, "operations", {"kind": {"delete", "maintenance_delete"}, "state": {"pending"}}, fields=("id",))
        if not jobs and not pending:
            return self.health()
        for job in jobs:
            try:
                with self._transaction() as state:
                    if require(state, "operations", job["operation_id"])["result"].get("database_cleanup"):
                        continue
                    blob = deepcopy(require(state, "blobs", job["blob_id"]))
                    if select(state, "artifacts", {"blob_id": {blob["id"]}}, fields=("id",)):
                        raise IntegrityError("Cleanup job references live bytes")
                    unsettled = select(state, "upload_intents", {"blob_id": {blob["id"]}, "state": {"pending", "cancelled"}})
                    if any(time.time() - i["started_at"] < self.config.maintenance.orphan_grace_seconds for i in unsettled):
                        continue
                self._delete_blob(blob)
                error = None
            except (OSError, Unavailable, IntegrityError):
                error = "Object deletion unavailable; retry pending"
            with self._transaction(write=True) as state:
                current = require(state, "object_jobs", job["id"])
                if current["state"] == "succeeded":
                    continue
                current["attempts"] += 1
                current["last_error"] = error
                if error:
                    current["next_attempt_at"] = time.time() + min(self.config.maintenance.retry_max_seconds,
                        self.config.maintenance.retry_initial_seconds * 2 ** min(current["attempts"], 16))
                else:
                    current["state"] = "succeeded"
                    state["blobs"][job["blob_id"]]["state"] = "deleted"
                    for intent in select(state, "upload_intents", {"blob_id": {job["blob_id"]}, "state": {"pending", "cancelled"}}):
                        intent["state"] = "cleaned"
        self._process_prefix_cleanup()
        with self._transaction(write=True) as state:
            for op in select(state, "operations", {"kind": {"delete", "maintenance_delete"}, "state": {"pending"}}):
                if op["result"].get("database_cleanup") or op["result"].get("prefixes"):
                    continue
                if select(state, "object_jobs", {"operation_id": {op["id"]}}, exclude={"state": {"succeeded"}}, fields=("id",)):
                    continue
                remove(state, "runs", {"id": op["result"].get("runs", [])})
                remove(state, "episodes", {"experiment_id": op["result"].get("experiments", [])})
                remove(state, "experiments", {"id": op["result"].get("experiments", [])})
                op["state"] = "succeeded"
        return self.health()

    def reconcile(self):
        self._researcher()
        with self._transaction(write=True) as state:
            for intent in state["upload_intents"].values():
                if intent["state"] != "pending" or time.time() - intent["started_at"] < self.config.maintenance.orphan_grace_seconds:
                    continue
                intent["state"] = "cancelled"
                state["operations"][intent["operation_id"]]["state"] = "failed"
                blob = state["blobs"][intent["blob_id"]]
                if not any(a["blob_id"] == blob["id"] for a in state["artifacts"].values()) and blob["state"] != "delete_pending":
                    blob["state"] = "delete_pending"
                    id = uid()
                    state["object_jobs"][id] = {"id": id, "blob_id": blob["id"], "operation_id": intent["operation_id"],
                        "state": "pending", "attempts": 0, "next_attempt_at": 0, "last_error": None}
        self.process_pending_operations()
        errors = []
        with self._transaction() as state:
            blobs = deepcopy([b for b in state["blobs"].values() if b["state"] == "ready"])
        for blob in blobs:
            try:
                content = self._read_blob(blob)
                if len(content) != blob["size_bytes"] or sha256(content).hexdigest() != blob["sha256"]:
                    raise IntegrityError("Corrupt bytes")
            except (OSError, Unavailable, IntegrityError):
                errors.append(blob["id"])
        return {"integrity_errors": errors}

    def health(self):
        with self._transaction() as state:
            return {**deepcopy(state["meta"]), "pending_jobs": len(select(state, "object_jobs", {"state": {"pending"}}, fields=("id",)))}

    def capabilities(self):
        return {"core_queries": True, "artifacts": True, "checkpoint_metadata": True,
                "multi_host_writes": False, "full_text": False, "vector_search": False}

    def migrate_schema(self):
        self._researcher()
        with self._transaction() as state:
            if state["meta"]["schema_version"] != 1:
                raise IntegrityError("Unsupported logical schema version")
        return {"schema_version": 1}

    def export_bundle(self, path):
        from .bundle import export_bundle
        return export_bundle(self, path)

    def import_bundle(self, path, *, key):
        from .bundle import import_bundle
        return import_bundle(self, path, key)
