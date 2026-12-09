"""Bounded PostgreSQL cleanup of an exclusively experiment-owned catalog."""
from .models import now, uid
from .selection import RUN_TABLES, select


class OwnedDeletion:
    def _queue_experiment_delete(self, state, plan, operation):
        if not plan.experiments or plan.analyses:
            return False
        artifacts = select(state, "artifacts", {"id": plan.artifacts})
        # Legacy stores must finish ownership backfill before using this fast path.
        if any(a.get("experiment_id") not in plan.experiments for a in artifacts):
            return False
        conn = state["runs"].conn
        if conn.execute("SELECT 1 FROM record_payloads WHERE experiment_id IS NULL LIMIT 1").fetchone():
            return False
        for run in select(state, "runs", {"id": plan.runs}):
            if run["experiment_id"] not in plan.experiments:
                return False
        blob_ids = {a["blob_id"] for a in artifacts}
        blob_ids.update(row["id"] for row in select(state, "blobs", {"experiment_id": plan.experiments},
            exclude={"state": {"deleted"}}, fields=("id",)))
        state["blobs"].prefetch(blob_ids)
        for identity in blob_ids:
            blob = state["blobs"][identity]
            if blob.get("experiment_id") not in plan.experiments:
                return False
        jobs = {identity: uid() for identity in blob_ids}
        state["object_jobs"].prefetch(jobs.values())
        for identity, job in jobs.items():
            state["blobs"][identity]["state"] = "delete_pending"
            state["object_jobs"][job] = {"id": job, "blob_id": identity, "operation_id": operation["id"],
                "state": "pending", "attempts": 0, "next_attempt_at": 0, "last_error": None}
        return True

    def _process_experiment_deletions(self, limit=8):
        from psycopg import sql
        for _ in range(limit):
            with self._transaction(write=True) as state:
                operations = select(state, "operations", {"kind": {"delete"}, "state": {"pending"}})
                operation = next((op for op in operations if op["result"].get("database_cleanup")), None)
                if operation is None:
                    return
                result = operation["result"]
                experiments = result["experiments"]
                conn = state["runs"].conn
                conn.execute("SELECT set_config('quorum.deleting_experiments', %s, true)", (','.join(experiments),))
                if result["remaining_runs"]:
                    run = result["remaining_runs"].pop(0)
                    # Deferred FKs are checked after this complete run has been removed.
                    for table in RUN_TABLES:
                        conn.execute(sql.SQL("DELETE FROM {} WHERE run_id=%s").format(sql.Identifier(table)), (run,))
                    conn.execute("DELETE FROM run_lineage WHERE child_run_id=%s", (run,))
                else:
                    phase = result["database_phase"]
                    if phase == "records":
                        result["database_phase"] = "links"
                    elif phase == "links":
                        deleted = conn.execute("""DELETE FROM record_payload_links WHERE ctid IN (
                            SELECT ctid FROM record_payload_links WHERE experiment_id=ANY(%s::uuid[]) LIMIT 10000)
                            RETURNING 1""", (experiments,)).fetchall()
                        if not deleted:
                            result["database_phase"] = "payloads"
                    elif phase == "payloads":
                        deleted = conn.execute("""DELETE FROM record_payloads WHERE id IN (
                            SELECT id FROM record_payloads WHERE experiment_id=ANY(%s::uuid[]) LIMIT 1000)
                            RETURNING id""", (experiments,)).fetchall()
                        if deleted:
                            conn.execute("DELETE FROM record_gc_candidates WHERE id=ANY(%s::uuid[])", ([r[0] for r in deleted],))
                        else:
                            result["database_phase"] = "artifacts"
                    else:
                        ids = [r[0] for r in conn.execute("SELECT id FROM artifacts WHERE storage_experiment_id=ANY(%s::uuid[]) LIMIT 1000", (experiments,))]
                        if ids:
                            conn.execute("DELETE FROM artifact_dependencies WHERE artifact_id=ANY(%s::uuid[])", (ids,))
                            conn.execute("DELETE FROM artifacts WHERE id=ANY(%s::uuid[])", (ids,))
                        else:
                            result["database_cleanup"] = False
                result["database_batches"] += 1
                result["cleanup_updated_at"] = now()
