"""Internal portable transfer. Never expose persistence adapters to consumers."""

import json
import os
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from .analysis import ANALYSIS_TABLES
from .blob_codec import encode as encode_blob
from .blob_codec import prepare as prepare_blob
from .common import TABLES, require
from .errors import Conflict, DependencyConflict, IntegrityError
from .ingest_graph import IngestGraph
from .models import (
    Analysis,
    Artifact,
    Checkpoint,
    CommitBatch,
    Episode,
    Event,
    Experiment,
    MetricDefinition,
    MetricResult,
    ModelCall,
    Receipt,
    Run,
    StateRecord,
    canonical,
    canonical_commit_hash,
    digest,
    now,
    uid,
    validate_artifact_bytes,
    validate_scientific_config,
)
from .references import reachable
from .selection import select

TRANSFER = tuple(t for t in TABLES if t not in {"schema_migrations", "upload_intents", "object_jobs", *ANALYSIS_TABLES})
MODELS = {"experiments": Experiment, "episodes": Episode, "runs": Run, "artifacts": Artifact,
          "events": Event, "model_calls": ModelCall, "checkpoints": Checkpoint, "state_records": StateRecord,
          "metric_definitions": MetricDefinition, "metric_results": MetricResult, "analyses": Analysis}


def validate_graph(tables):
    if isinstance(tables, dict) and set(tables) == set(TRANSFER) - {"record_payloads"}:
        tables["record_payloads"] = {}  # Legacy bundles contain inline evidence.
    if not isinstance(tables, dict) or set(tables) != set(TRANSFER):
        raise IntegrityError("Bundle table set is incompatible")
    for table, rows in tables.items():
        if not isinstance(rows, dict):
            raise IntegrityError("Invalid table records")
        for id, row in rows.items():
            if not isinstance(row, dict) or str(UUID(id)) != id or row.get("id") != id:
                raise IntegrityError("Invalid record identity")
            if table in MODELS:
                model = MODELS[table]
                fields = {f.alias or name for name, f in model.model_fields.items()}
                model.model_validate({k: v for k, v in row.items() if k in fields})
    if any(op.get("kind") != "commit" or op.get("state") != "succeeded" for op in tables["operations"].values()):
        raise IntegrityError("Bundles may contain only completed commit operations")
    if reachable(tables) != set(tables["record_payloads"]):
        raise IntegrityError("Bundle contains unreferenced record payloads")
    # Verify canonical logical bytes without expanding every shared payload into
    # every event and commit. The expanded history can be gigabytes larger than
    # its portable reference graph. No integrity/dependency checks are omitted.
    graph = IngestGraph()
    graph.add(tables['record_payloads'])
    for table in ('run_commits', 'events'):
        if any(row.get('record_encoding', 1) != 1 for row in tables[table].values()):
            raise IntegrityError('Unsupported record reference encoding')

    def commit_events(commit):
        if 'record_encoding' not in commit:
            return commit['events']
        events = []
        for identity in commit['events']:
            event = require(tables, 'events', identity)
            if event['run_id'] != commit['run_id'] or event['commit_seq'] != commit['seq']:
                raise IntegrityError('Missing or foreign committed event reference')
            fields = {field: event[field] for field in Event.model_fields}
            if 'record_encoding' not in event:
                fields['payload_json'] = graph.encode(fields['payload_json'])
            events.append(fields)
        return events
    for episode in tables["episodes"].values():
        require(tables, "experiments", episode["experiment_id"])
    for run in tables["runs"].values():
        if run.get("recording_pending"):
            raise Conflict("Ingest pending raw recordings before transferring runs")
        validate_scientific_config(run["config_json"])
        if require(tables, "episodes", run["episode_id"])["experiment_id"] != run["experiment_id"]:
            raise DependencyConflict("Run/episode experiment mismatch")
        if run["status"] == "deleting":
            raise Conflict("Cannot transfer a deleting run")
        if run["config_hash"] != digest(run["config_json"]):
            raise IntegrityError("Run config hash mismatch")
        commits = sorted((c for c in tables["run_commits"].values() if c["run_id"] == run["id"]), key=lambda c: c["seq"])
        previous = None
        for seq, commit in enumerate(commits, 1):
            logical = {**commit, 'events': commit_events(commit)}
            CommitBatch.model_validate({k: logical[k] for k in CommitBatch.model_fields})
            hash_value = graph.digest if 'record_encoding' in commit else digest
            if commit["seq"] != seq or commit["previous_hash"] != previous or canonical_commit_hash(logical, hash_value=hash_value) != commit["record_hash"]:
                raise IntegrityError("Broken canonical commit chain")
            require(tables, "operations", commit["operation_id"])
            for id in commit["artifact_ids"]:
                artifact = require(tables, "artifacts", id)
                if artifact["owner"] != {"kind": "run", "id": run["id"]}:
                    raise DependencyConflict("Foreign commit artifact")
            for id in commit["model_call_ids"]:
                if require(tables, "model_calls", id)["run_id"] != run["id"]:
                    raise DependencyConflict("Foreign recorded call")
            previous = commit["record_hash"]
        if len(commits) != run["last_commit_seq"] or previous != run["last_commit_hash"]:
            raise IntegrityError("Run boundary disagrees with its journal")
        events = sorted((e for e in tables["events"].values() if e["run_id"] == run["id"]), key=lambda e: e["seq"])
        expected_events = [(c["seq"], event, 'record_encoding' in c) for c in commits for event in commit_events(c)]
        if len(events) != len(expected_events):
            raise IntegrityError("Event index disagrees with commits")
        event_fields = set(Event.model_fields)
        for seq, (event, (commit_seq, expected, packed)) in enumerate(zip(events, expected_events), 1):
            actual_hash = (graph.digest if 'record_encoding' in event else digest)({k: event[k] for k in event_fields})
            expected_hash = (graph.digest if packed else digest)(expected)
            if event["seq"] != seq or event["commit_seq"] != commit_seq or actual_hash != expected_hash:
                raise IntegrityError("Event index payload differs from the canonical record")
    for experiment in tables["experiments"].values():
        validate_scientific_config(experiment["config_json"])
        if experiment.get("deleting") or experiment["config_hash"] != digest(experiment["config_json"]):
            raise IntegrityError("Invalid experiment boundary")
    commits = {(c["run_id"], c["seq"]): c for c in tables["run_commits"].values()}
    for table in ("run_commits", "events", "model_calls", "checkpoints", "state_records", "metric_results", "analysis_runs", "commit_artifacts", "commit_model_calls", "event_links"):
        for row in tables[table].values():
            require(tables, "runs", row["run_id"])
            seq = row.get("commit_seq", row.get("source_commit_seq"))
            if seq is not None and (row["run_id"], seq) not in commits:
                raise DependencyConflict("Missing committed boundary")
            for field in ("payload_artifact_id", "request_artifact_id", "response_artifact_id", "manifest_artifact_id", "artifact_id", "series_artifact_id"):
                if row.get(field):
                    if require(tables, "artifacts", row[field])["owner"] != {"kind": "run", "id": row["run_id"]}:
                        raise DependencyConflict("Foreign artifact reference")
            if row.get("commit_id") and require(tables, "run_commits", row["commit_id"])["run_id"] != row["run_id"]:
                raise DependencyConflict("Foreign commit binding")
    for row in tables["metric_results"].values():
        require(tables, "metric_definitions", row["definition_id"])
    for row in tables["event_links"].values():
        source = require(tables, "events", row["source_event_id"])
        target = require(tables, "events", row["target_event_id"])
        if source["run_id"] != row["run_id"] or target["run_id"] != row["run_id"] or source["seq"] >= target["seq"]:
            raise DependencyConflict("Invalid event link")
    for row in tables["commit_model_calls"].values():
        if require(tables, "model_calls", row["model_call_id"])["run_id"] != row["run_id"]:
            raise DependencyConflict("Foreign model binding")
    for row in tables["analysis_runs"].values():
        analysis = require(tables, "analyses", row["analysis_id"])
        commit = require(tables, "run_commits", row["commit_id"])
        if analysis["inputs"].get(row["run_id"]) != commit["seq"] or row["source_commit_hash"] != commit["record_hash"]:
            raise DependencyConflict("Invalid analysis input boundary")
    for table, field, list_field in [("commit_artifacts", "artifact_id", "artifact_ids"),
                                      ("commit_model_calls", "model_call_id", "model_call_ids")]:
        expected = {(c["id"], id) for c in tables["run_commits"].values() for id in c[list_field]}
        actual = {(r["commit_id"], r[field]) for r in tables[table].values()}
        if expected != actual or len(actual) != len(tables[table]):
            raise DependencyConflict("Missing or duplicate canonical commit bindings")
    expected = {(r["id"], source) for r in tables["events"].values() for source in r["source_event_ids"]}
    actual = {(r["target_event_id"], r["source_event_id"]) for r in tables["event_links"].values()}
    if expected != actual or len(actual) != len(tables["event_links"]):
        raise DependencyConflict("Event source links are not registered")
    expected = {(a["id"], run_id, seq) for a in tables["analyses"].values() for run_id, seq in a["inputs"].items()}
    actual = {(r["analysis_id"], r["run_id"], tables["run_commits"][r["commit_id"]]["seq"]) for r in tables["analysis_runs"].values()}
    if expected != actual or len(actual) != len(tables["analysis_runs"]):
        raise DependencyConflict("Analysis inputs are not completely registered")
    for row in tables["artifacts"].values():
        owner = row["owner"]
        require(tables, {"run": "runs", "experiment": "experiments", "analysis": "analyses"}[owner["kind"]], owner["id"])
        blob = require(tables, "blobs", row["blob_id"])
        projection = row.get("storage_projection")
        physical = ({**row, "sha256": projection["source_sha256"], "size_bytes": projection["source_size_bytes"]}
                    if projection else row)
        if projection and projection["offset"] + row["size_bytes"] > physical["size_bytes"]:
            raise IntegrityError("Invalid artifact projection range")
        if row.get("storage_slice") is not None:
            from .chunks import member_slice
            member_slice(row, blob)
        elif physical["sha256"] != blob["sha256"] or physical["size_bytes"] != blob["size_bytes"]:
            raise IntegrityError("Artifact digest disagrees with blob inventory")
    edges = {id: set(row["dependencies"]) for id, row in tables["artifacts"].items()}
    actual = {id: set() for id in edges}
    for edge in tables["artifact_dependencies"].values():
        require(tables, "artifacts", edge["artifact_id"])
        require(tables, "artifacts", edge["required_artifact_id"])
        actual[edge["artifact_id"]].add(edge["required_artifact_id"])
    if edges != actual:
        raise DependencyConflict("Manifest dependencies are not registered")
    if sum(map(len, actual.values())) != len(tables["artifact_dependencies"]):
        raise DependencyConflict("Duplicate artifact dependencies")
    def acyclic(graph):
        remaining = {k: set(v) for k, v in graph.items()}
        while remaining:
            roots = {k for k, v in remaining.items() if not v}
            if not roots:
                raise DependencyConflict("Cyclic dependency graph")
            remaining = {k: v - roots for k, v in remaining.items() if k not in roots}
    acyclic(edges)
    parents = {id: set() for id in tables["runs"]}
    for lineage in tables["run_lineage"].values():
        parent = require(tables, "runs", lineage["parent_run_id"])
        child = require(tables, "runs", lineage["child_run_id"])
        ck = require(tables, "checkpoints", lineage["checkpoint_id"])
        if (lineage["id"] != child["id"] or parent["episode_id"] != child["episode_id"] or ck["run_id"] != parent["id"]
                or ck["commit_seq"] != lineage["inherited_through_seq"] or ck["completeness"] != "complete"
                or not ck["capabilities_json"].get("fork")):
            raise DependencyConflict("Invalid branch provenance")
        parents[child["id"]].add(parent["id"])
    acyclic(parents)
    bases = {id: set() for id in tables["state_records"]}
    for row in tables["state_records"].values():
        if row["base_state_id"]:
            base = require(tables, "state_records", row["base_state_id"])
            if base["run_id"] != row["run_id"] or base["commit_seq"] > row["commit_seq"]:
                raise DependencyConflict("Invalid state base")
            bases[row["id"]].add(base["id"])
    acyclic(bases)
    for row in tables["checkpoints"].values():
        commit = commits[(row["run_id"], row["commit_seq"])]
        if row["state_hash"] != commit["state_hash"] or row["sim_time_us"] != commit["sim_time_us"]:
            raise IntegrityError("Checkpoint does not match its recorded boundary")
        if tables["artifacts"][row["manifest_artifact_id"]]["kind"] != "checkpoint_manifest":
            raise IntegrityError("Unvalidated checkpoint manifest")
    validate_identities(tables)


def validate_identities(tables):
    for table, keys in {"experiments": ("name", "version"), "episodes": ("experiment_id", "episode_key"),
                        "model_calls": ("run_id", "actor_id", "decision_index", "purpose", "attempt"),
                        "metric_definitions": ("namespace", "name", "version", "code_hash"),
                        "metric_results": ("run_id", "metric_key"), "operations": ("key",)}.items():
        identities = [canonical([r[k] for k in keys]) for r in tables[table].values()]
        if len(identities) != len(set(identities)):
            raise Conflict("Duplicate logical identity in imported records")
    names = [canonical([r["owner"], r["logical_name"]]) for r in tables["artifacts"].values()]
    if len(names) != len(set(names)):
        raise Conflict("Duplicate logical artifact name")


def equivalent(table, first, second):
    ignore = {"key"} if table == "operations" else {"blob_id", "storage_slice", "storage_projection"} if table == "artifacts" else set()
    if table == "metric_definitions":
        # Independent stores may register the same immutable definition at different times.
        ignore = {"created_at"}
    if table not in {"runs", "episodes", "experiments", "record_payloads"}:
        ignore |= {"experiment_id", "owner_prefix"}
    return {k: v for k, v in first.items() if k not in ignore} == {k: v for k, v in second.items() if k not in ignore}


def export_bundle(backend, path):
    backend._researcher()
    path = Path(path).absolute()
    if path.exists():
        raise Conflict("Export destination already exists")
    with backend._transaction() as state:
        if any(p["history"] != "materialized" for p in state["analysis_publications"].values()):
            raise Conflict("Materialize archived runs before exporting a combined history bundle")
        if any(op["state"] == "pending" and op["kind"] != "maintenance_delete" for op in state["operations"].values()):
            raise Conflict("Finish pending operations before exporting")
        tables = {t: deepcopy(state[t]) for t in TRANSFER}
        meta = deepcopy(state["meta"])
        # Portable v1 bundles contain logical bytes, independent of chunk layout.
        blobs, sources = {}, {}
        for artifact in tables["artifacts"].values():
            sliced = artifact.pop('storage_slice', None)
            projected = artifact.pop('storage_projection', None)
            if sliced is not None or projected is not None:
                artifact['blob_id'] = str(uuid5(NAMESPACE_URL, 'quorum:logical-blob:' + artifact['owner']['id'] + ':' + artifact['sha256']))
            identity = artifact['blob_id']
            blobs[identity] = {'id': identity, 'sha256': artifact['sha256'], 'size_bytes': artifact['size_bytes']}
            sources[identity] = artifact['id']
        tables['blobs'] = blobs
        operation_ids = {c["operation_id"] for c in tables["run_commits"].values()}
        tables["operations"] = {id: op for id, op in tables["operations"].items() if id in operation_ids}
    validate_graph(tables)
    manifest = {"format": 1, "source_store_id": meta["store_id"], "source_revision": meta["revision"], "tables": tables}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uid() + ".tmp")
    try:
        total = len(canonical(manifest))
        if total > backend.config.artifacts.max_bundle_bytes:
            raise ValueError("Bundle exceeds configured size limit")
        with backend.read_session():
            with backend._transaction() as state:
                if state["meta"]["revision"] != meta["revision"]:
                    raise Conflict("Source changed during export; retry from a stable boundary")
            with ZipFile(temporary, "x", compression=ZIP_DEFLATED, compresslevel=6) as bundle:
                bundle.writestr("manifest.json", canonical(manifest))
                seen = set()
                for blob in blobs.values():
                    if blob["sha256"] in seen:
                        continue
                    content = backend.read_artifact(sources[blob['id']])
                    if len(content) != blob["size_bytes"] or sha256(content).hexdigest() != blob["sha256"]:
                        raise IntegrityError("Cannot export corrupt artifact bytes")
                    total += len(content)
                    if total > backend.config.artifacts.max_bundle_bytes:
                        raise ValueError("Bundle exceeds configured size limit")
                    bundle.writestr("blobs/" + blob["sha256"], content)
                    seen.add(blob["sha256"])
        with backend._transaction() as state:
            if state["meta"]["revision"] != meta["revision"]:
                raise Conflict("Source changed during export; retry from a stable boundary")
        with temporary.open("r+b") as stream:
            os.fsync(stream.fileno())
        os.link(temporary, path)  # Atomic publication, without overwriting another export.
    finally:
        temporary.unlink(missing_ok=True)
    return {"source_store_id": meta["store_id"], "source_revision": meta["revision"], "counts": {t: len(r) for t, r in tables.items()}}


def read_bundle(backend, path):
    try:
        with ZipFile(path) as bundle:
            files = bundle.infolist()
            names = [f.filename for f in files]
            if len(set(names)) != len(names) or sum(f.file_size for f in files) > backend.config.artifacts.max_bundle_bytes:
                raise IntegrityError("Duplicate archive entries or oversized bundle")
            manifest = json.loads(bundle.read("manifest.json"))
            if (not isinstance(manifest, dict) or type(manifest.get("format")) is not int
                    or manifest["format"] != 1
                    or set(manifest) != {"format", "source_store_id", "source_revision", "tables"}):
                raise IntegrityError("Unsupported bundle format")
            validate_graph(manifest["tables"])
            tables = manifest["tables"]
            if set(tables["blobs"]) != {a["blob_id"] for a in tables["artifacts"].values()}:
                raise IntegrityError("Bundle contains unreferenced blobs")
            if set(tables["operations"]) != {c["operation_id"] for c in tables["run_commits"].values()}:
                raise IntegrityError("Bundle contains unrelated operations")
            for table in ("experiments", "episodes", "runs", "analyses"):
                for row in tables[table].values():
                    backend._metadata(row["metadata_json"])
            expected = {"manifest.json"} | {"blobs/" + b["sha256"] for b in manifest["tables"]["blobs"].values()}
            if set(names) != expected:
                raise IntegrityError("Bundle inventory mismatch")
            contents = {}
            for id, blob in manifest["tables"]["blobs"].items():
                content = bundle.read("blobs/" + blob["sha256"])
                if len(content) != blob["size_bytes"] or len(content) > backend.config.artifacts.max_upload_bytes or sha256(content).hexdigest() != blob["sha256"]:
                    raise IntegrityError("Bundle blob checksum or size mismatch")
                contents[id] = content
            for artifact in manifest["tables"]["artifacts"].values():
                validate_artifact_bytes(artifact, contents[artifact["blob_id"]])
            return manifest, contents
    except (BadZipFile, KeyError, ValueError, TypeError) as exc:
        raise IntegrityError("Malformed or incompatible bundle") from exc


def import_bundle(backend, path, key):
    backend._researcher()
    manifest, contents = read_bundle(backend, path)
    return _import_bundle(backend, manifest, contents, key)


def _import_bundle(backend, manifest, contents, key, *, required_run=None):
    tables = manifest["tables"]
    from .ownership import scope_tables
    contents = scope_tables(tables, contents)
    for op in tables["operations"].values():
        op["key"] = f"import:{manifest['source_store_id']}:{op['id']}"
    request = digest(manifest)
    # Inspect existing artifacts without changing their physical representation.
    # Persist packing settings so an interrupted import resumes the same objects.
    with backend._transaction() as state:
        previous = backend._find_operation(state, key)
        existing_ids = ({a['id'] for a in select(state, 'artifacts', {'id': tables['artifacts']}, fields=('id',))}
                        if previous is None else set())
        packing = previous['result'].get('packing') if previous else {
            'limits': backend.config.artifacts.model_dump(),
            'preserved': sorted({a['blob_id'] for a in tables['artifacts'].values()
                                 if a['id'] in existing_ids})}
        if previous and previous['state'] == 'succeeded':
            if previous['request_hash'] != backend._request_hash({'kind': 'import', 'request': request}):
                raise Conflict('Idempotency key reused with different content')
            return Receipt(operation_id=previous['id'], result=deepcopy(previous['result']))
    if packing is not None:
        from .import_packing import pack_import
        limits = type(backend.config.artifacts).model_validate(packing['limits'])
        physical = pack_import(tables, contents, limits, packing['preserved'])
    else:  # Resume reservations made by the previous standalone-object importer.
        physical = {identity: prepare_blob(content) for identity, content in contents.items()}
    def reserve(state, op):
        if required_run is not None:
            backend._run(state, required_run)
        backend._prepare_import(state, tables)
        owners = {}
        # Fail before uploading if an immutable domain identity conflicts.
        for table, rows in tables.items():
            if table in {"blobs", "artifacts"}:
                continue
            for id, row in rows.items():
                if id in state[table] and not equivalent(table, state[table][id], row):
                    raise Conflict("Import would overwrite an existing record")
            if table in {"experiments", "episodes", "runs", "analyses"}:
                owners[table] = [id for id in rows if id in state[table]]
        existing_members = {}
        existing_artifacts = {a['id']: a for a in select(state, 'artifacts', {'id': tables['artifacts']})}
        for identity, artifact in tables['artifacts'].items():
            existing = existing_artifacts.get(identity)
            if existing is not None:
                if not equivalent('artifacts', existing, artifact):
                    raise Conflict('Import would overwrite an existing artifact')
                if packing is not None and artifact['blob_id'] not in packing['preserved']:
                    raise Conflict('Artifacts appeared during import preparation; retry the import')
                if existing.get('storage_slice') is not None or existing.get('storage_projection') is not None:
                    existing_members[artifact['blob_id']] = deepcopy(existing)
        mapping, intents, slices = {}, [], {}
        for source_id, source in tables["blobs"].items():
            member = existing_members.get(source_id)
            if member is not None:
                blob = require(state, 'blobs', member['blob_id'])
                if blob['state'] != 'ready':
                    raise Conflict('Existing artifact chunk is being deleted')
                slices[source_id] = member
            else:
                blob = next(iter(select(state, "blobs", {"sha256": {source["sha256"]}, "state": {"ready"}, "owner_prefix": {source["owner_prefix"]}})), None)
            if blob is None:
                id = uid()
                blob = {**source, "id": id, "state": "reserved", "object_key": f"{source['owner_prefix']}/{id}/{source['sha256']}",
                        "version_id": None, "created_at": now(), **physical[source_id][0]}
                state["blobs"][id] = blob
            mapping[source_id] = blob["id"]
            id = uid()
            state["upload_intents"][id] = {"id": id, "operation_id": op["id"], "blob_id": blob["id"],
                "state": "pending", "started_at": time.time(), "spec": {"owner": {"kind": "analysis", "id": op["id"]}}}
            intents.append(id)
        op["state"] = "pending"
        return {"mapping": mapping, "intents": intents, "owners": owners, "slices": slices, "packing": packing}
    receipt = backend._mutation("import", request, key, reserve,
                                transaction=lambda: backend._import_transaction(key))
    if receipt.state == "succeeded":
        return receipt
    if receipt.state != "pending":
        raise Conflict("Import was cancelled; cleanup before retrying with a new operation")
    if receipt.result.get('packing') != packing:
        raise Conflict('Concurrent import reserved a different packing layout; retry the import')
    versions = {}
    # One metadata read, rather than one transaction/store load per artifact.
    with backend._transaction() as state:
        ids = set(receipt.result['mapping'].values())
        blobs = {b['id']: deepcopy(b) for b in select(state, 'blobs', {'id': ids})}
        if set(blobs) != ids:
            raise IntegrityError('Import blob metadata is missing')

    def transfer(item):
        source_id, blob_id = item
        blob = blobs[blob_id]
        member = receipt.result.get('slices', {}).get(source_id)
        if member is not None:
            from .chunks import decode_member, member_slice
            projection = member.get('storage_projection')
            source = ({**member, 'sha256': projection['source_sha256'],
                       'size_bytes': projection['source_size_bytes']} if projection else member)
            if member.get('storage_slice') is not None:
                part = member_slice(member, blob)
                content = decode_member(source, part,
                    backend._read_blob_range(blob, part['offset'], part['stored_size_bytes']))
            else:
                content = backend._read_blob(blob)
            if projection:
                content = content[projection['offset']:projection['offset'] + member['size_bytes']]
            if content != contents[source_id]:
                raise IntegrityError('Existing chunk member differs from imported evidence')
            return blob_id, blob.get('version_id')
        metadata, encoded = physical[source_id]
        if blob.get("encoding", "identity") != metadata["encoding"]:
            encoded = encode_blob(contents[source_id], blob.get("encoding", "identity"))
        version = blob.get('version_id') if blob['state'] == 'ready' else backend._write_blob(blob, encoded)
        content = backend._read_blob({**blob, "version_id": version})
        if sha256(content).hexdigest() != blob["sha256"] or len(content) != blob["size_bytes"]:
            raise IntegrityError("Imported object failed verification")
        return blob_id, version

    # The file backend stays serial. Remote I/O has bounded work and memory;
    # publication remains atomic, and failures leave a resumable pending import.
    workers = backend.config.artifacts.import_workers if backend.config.backend == 'postgres_minio' else 1
    items = iter(receipt.result['mapping'].items())
    if workers == 1:
        versions.update(transfer(item) for item in items)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = set()
            while True:
                while len(pending) < workers:
                    item = next(items, None)
                    if item is None:
                        break
                    pending.add(pool.submit(transfer, item))
                if not pending:
                    break
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    blob_id, version = future.result()
                    versions[blob_id] = version
    imported = {t: deepcopy(rows) for t, rows in tables.items() if t != "blobs"}
    for row in imported["artifacts"].values():
        member = receipt.result.get('slices', {}).get(row['blob_id'])
        if member is not None:
            for field in ('storage_slice', 'storage_projection'):
                if member.get(field) is not None:
                    row[field] = member[field]
        row["blob_id"] = receipt.result["mapping"][row["blob_id"]]
    with backend._import_transaction(key) as state:
        op = require(state, "operations", receipt.operation_id)
        if op["state"] == "succeeded":
            return Receipt(operation_id=op["id"], result=deepcopy(op["result"]))
        if op["state"] != "pending":
            raise Conflict("Import was fenced")
        for table, identities in receipt.result.get("owners", {}).items():
            if any(identity not in state[table] for identity in identities):
                raise Conflict("Import owner was deleted during upload")
        for blob_id, version in versions.items():
            blob = state["blobs"][blob_id]
            if blob["state"] not in {"reserved", "ready"}:
                raise Conflict("Imported bytes were fenced")
            if blob["state"] == "reserved":
                blob.update(state="ready", version_id=version)
        backend._import_records(state, imported)
        for id in receipt.result["intents"]:
            intent = state["upload_intents"][id]
            if intent["state"] != "pending":
                raise Conflict("Import intent was fenced")
            intent["state"] = "succeeded"
        op.update(state="succeeded", result={"source_store_id": manifest["source_store_id"],
            "counts": {t: len(r) for t, r in tables.items()}})
    return Receipt(operation_id=receipt.operation_id, result=deepcopy(op["result"]))
