"""Durable, leased archive materialization requests; no provider execution."""
import time
from threading import Event, Thread
from uuid import uuid4

from .errors import NotFound


def enqueue(backend, run_id):
    backend._researcher()
    with backend._import_transaction("archive-jobs") as state:
        run = backend._run(state, run_id)
        publication = state["analysis_publications"].get(run_id)
        if not publication or publication["archive"] != "verified":
            raise NotFound("Verified archive is unavailable")
        current = state["archive_jobs"].get(run_id)
        if current and current["status"] in {"queued", "running", "succeeded"}:
            return dict(current)
        job = dict(id=run_id, run_id=run_id, experiment_id=run["experiment_id"],
            status="succeeded" if publication["history"] == "materialized" else "queued", error=None,
            lease_until=0, token=None, updated_at=time.time())
        state["archive_jobs"][run_id] = job
        return job


def process(backend, limit=1):
    backend._researcher()
    results = []
    for _ in range(min(max(limit, 0), 8)):
        with backend._import_transaction("archive-jobs") as state:
            table = state["archive_jobs"]
            if hasattr(table, "conn"):
                rows = table.conn.execute("SELECT data FROM archive_jobs WHERE data->>'status'='queued' "
                    "OR (data->>'status'='running' AND (data->>'lease_until')::double precision < %s) "
                    "ORDER BY (data->>'updated_at')::double precision LIMIT 1", (time.time(),))
                candidates = [r[0] for r in rows]
            else:
                candidates = sorted((j for j in table.values() if j["status"] == "queued"
                    or j["status"] == "running" and j["lease_until"] < time.time()), key=lambda j: j["updated_at"])[:1]
            if not candidates:
                break
            job = dict(candidates[0], status="running", token=str(uuid4()), lease_until=time.time() + 120)
            table[job["id"]] = job
        stop = Event()
        def heartbeat():
            while not stop.wait(15):
                try:
                    with backend._import_transaction("archive-jobs") as state:
                        current = state["archive_jobs"].get(job["id"])
                        if not current or current["token"] != job["token"]:
                            return
                        current.update(lease_until=time.time() + 120, updated_at=time.time())
                except Exception:
                    return  # Expired leases remain recoverable after a storage outage.
        thread = Thread(target=heartbeat, daemon=True)
        thread.start()
        status, error = "succeeded", None
        try:
            backend.materialize_archive(job["run_id"])
        except Exception as exc:
            status, error = "failed", type(exc).__name__
        finally:
            stop.set()
            thread.join()
        with backend._import_transaction("archive-jobs") as state:
            current = state["archive_jobs"].get(job["id"])
            if current and current["token"] == job["token"]:
                current.update(status=status, error=error, updated_at=time.time(), lease_until=0)
                results.append(dict(current))
    return results
