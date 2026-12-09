"""Explicit, resumable per-run artifact compaction and ownership backfill."""
from copy import deepcopy

from .errors import Conflict
from .ingest import IngestProjection
from .models import ArtifactSpec, now, uid
from .ownership import own_row
from .references import RecordPool
from .selection import RUN_TABLES, remove, select


def compact_run(backend, run_id, *, imported=False):
    backend._researcher()
    transaction = backend._import_transaction("compact:" + run_id) if imported else backend._transaction(write=True)
    with transaction as state:
        run = state["runs"][run_id]
        if run["status"] in {"queued", "running", "deleting"} or run.get("recording_pending"):
            if imported:
                return None
            raise Conflict("Backfill requires a closed, ingested run")
        rows = select(state, "artifacts", {"owner.kind": {"run"}, "owner.id": {run_id}})
        selected = {a["id"]: deepcopy(a) for a in rows if not a.get("storage_projection")
                    and (not a.get("storage_slice") and a["size_bytes"] <= min(backend.config.artifacts.chunk_member_bytes, backend.config.artifacts.chunk_target_bytes - 512)
                         or a.get("experiment_id") != run["experiment_id"]
                         or a["logical_name"].startswith("model-") and a["logical_name"].endswith("-request.json"))}
        before = {a["blob_id"] for a in selected.values()}
        # Read old references from this transaction while replacement chunks are staged.
        projection = IngestProjection(backend, state, run_id)
        names = {a["logical_name"]: a for a in rows}
        deferred, deduplicated = {}, []
        for name, row in names.items():
            if row["id"] in selected and name.startswith("model-") and name.endswith("-request.json"):
                source = names.get(name.removesuffix("-request.json") + "-record.json")
                if source:
                    deferred[row["id"]] = source["id"]
        def replace(identity, source=None):
            old = selected[identity]
            # Use the backend read session so SQL and file reads see one snapshot.
            token = backend._read_state.set(state)
            try:
                content = backend.read_artifact(identity)
            finally:
                backend._read_state.reset(token)
            spec = ArtifactSpec.model_validate({k: v for k, v in old.items() if k in ArtifactSpec.model_fields})
            source_bytes = projection.read_artifact(source) if source else None
            offset = source_bytes.find(content) if source_bytes is not None else -1
            del state["artifacts"][identity]
            remove(state, "artifact_dependencies", {"artifact_id": {identity}})
            if projection.chunks.names is not None:
                projection.chunks.names.discard(spec.logical_name)
            key = "compact-v1:" + identity + ":" + old["blob_id"]
            if offset >= 0:
                projection.put_artifact_view(spec, source, offset, len(content), old["sha256"], key=key)
                deduplicated.append(identity)
            else:
                projection.put_artifact(spec, content, key=key)
        for identity in selected.keys() - deferred.keys():
            replace(identity)
        for identity, source in deferred.items():
            replace(identity, source)
        projection.chunks.flush()
        # Views of moved sources retain their old blob until they are copied or
        # explicitly repointed; no referenced blob is reclaimed prematurely.
        for identity in before:
            if not select(state, "artifacts", {"blob_id": {identity}}, fields=("id",)):
                operation, job = uid(), uid()
                state["operations"][operation] = {"id": operation, "key": "compact-cleanup:" + operation,
                    "kind": "maintenance_delete", "state": "pending", "request_hash": "", "result": {}, "created_at": now()}
                state["object_jobs"][job] = {"id": job, "operation_id": operation, "blob_id": identity,
                    "state": "pending", "attempts": 0, "next_attempt_at": 0, "last_error": None}
                state["blobs"][identity]["state"] = "delete_pending"
        if not imported:
            source = RecordPool(state["record_payloads"])
            scoped = RecordPool(experiment_id=run["experiment_id"])
            for table in RUN_TABLES:
                for row in select(state, table, {"run_id": {run_id}}):
                    owned = own_row(state, table, row)
                    if table in {"events", "run_commits"} and row.get("record_encoding") == 1:
                        field = "payload_json" if table == "events" else "record_json"
                        source.prepare(row[field])
                        owned[field] = scoped.rescope(row[field], source)
                    state[table][row["id"]] = owned
            nodes = state["record_payloads"]
            if hasattr(nodes, "prefetch"):
                nodes.prefetch(scoped.nodes)
            for identity, node in scoped.nodes.items():
                nodes[identity] = node
            backend._prune_records(state)
        return {"run_id": run_id, "artifacts_repacked": len(selected), "requests_deduplicated": len(deduplicated)}


def main():
    import argparse

    from . import create_backend, load_config
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config")
    parser.add_argument("run_ids", nargs="+")
    args = parser.parse_args()
    with create_backend(load_config(args.config)) as backend:
        for run_id in args.run_ids:
            print(compact_run(backend, run_id), flush=True)
        backend.process_pending_operations()


if __name__ == "__main__":
    main()
