"""Bounded whole-run tasks. Only the coordinator writes the selected backend."""

import json
import logging
import shlex
import shutil
import sys
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import suppress
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import UUID, uuid4, uuid5

from quorum.core.config import RunConfig
from quorum.core.recording import code_fingerprint, environment_metadata
from quorum.services.engine_runs import scientific_config
from quorum.services.model_pacing import has_paced_models, shared_pacer
from quorum.services.progress import duration
from quorum.services.progress import log as progress_log
from quorum.services.run_progress import ProgressMonitor
from quorum.services.run_worker import run_worker
from quorum.storage.bundle import read_bundle
from quorum.storage.errors import NotFound
from quorum.storage.models import ArtifactSpec, Owner


def ingest_result(storage, job, result, content, limit):
    if not isinstance(content, bytes) or len(content) > limit:
        raise ValueError("Ray result exceeds configured transfer limit")
    if result["run_id"] != job["run_id"] or result["status"] not in {"completed", "failed", "cancelled"}:
        raise ValueError("Ray result identity or status differs")
    with TemporaryDirectory(prefix="quorum-ingest-") as directory:
        path = Path(directory) / "result.zip"
        path.write_bytes(content)
        manifest, contents = read_bundle(storage, path)
        tables = manifest["tables"]
        for table, identity in (("runs", job["run_id"]),
                                ("experiments", job["experiment"]["id"]),
                                ("episodes", job["episode"]["id"])):
            if set(tables[table]) != {identity}:
                raise ValueError("Ray result contains unexpected identities")
        run = tables["runs"][job["run_id"]]
        if (run["status"] != result["status"] or run["arm"] != job["arm"]
                or run["experiment_id"] != job["experiment"]["id"]
                or run["episode_id"] != job["episode"]["id"]
                or run["config_json"] != scientific_config(RunConfig.model_validate(job["config"]))
                or run["code_fingerprint"] != code_fingerprint()):
            raise ValueError("Ray result provenance differs")
        artifacts = [a for a in tables["artifacts"].values()
                     if a["owner"] == {"kind": "run", "id": job["run_id"]}
                     and a["logical_name"] == "result.json"]
        if len(artifacts) != 1:
            raise ValueError("Ray result evidence is missing")
        recorded = json.loads(contents[artifacts[0]["blob_id"]])["fields"]
        if any(recorded[key] != result[key] for key in ("status", "final_hash", "error")):
            raise ValueError("Ray result summary differs from recorded evidence")
        # Publish a small, explicitly provisional summary before heavy ingestion.
        # It never creates a completed run or substitutes for committed evidence.
        preview = dict(run_id=job['run_id'], seed=job['episode']['seed'], arm=job['arm'],
            status='evidence_importing', simulation_status=result['status'],
            metrics={m['metric_key']: m['value_json'] for m in tables['metric_results'].values()
                     if m['run_id']==job['run_id'] and type(m['value_json']) in (int,float)})
        content_preview = json.dumps(preview).encode()
        try:
            storage.get_experiment(job['experiment']['id'])
            preview_owner = True
        except NotFound:
            preview_owner = False
        if preview_owner and len(content_preview) <= 65536:
            name = f"run-preview.{job['run_id']}.json"
            artifact = ArtifactSpec(id=str(uuid5(UUID(job['experiment']['id']),name)),
                owner=Owner(kind='experiment',id=job['experiment']['id']), logical_name=name,
                media_type='application/json', created_at=job['experiment']['created_at'])
            storage.put_artifact(artifact,content_preview,key=name)
        try:
            policy = job.get("publication")
            storage.publish_bundle(path, key="ray-result:" + job["run_id"],
                materialize=policy["materialization"] == "full" if policy else None)
        except Exception:
            recovery = Path(storage.recording_root) / "ray-results" / f"{UUID(job['run_id'])}-{uuid4().hex}.zip"
            try:
                recovery.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, recovery)
                progress_log.error("[run %s] Import failed; result bundle retained at %s",
                                   job["run_id"], recovery)
            except OSError:
                progress_log.exception("[run %s] Could not retain failed import bundle", job["run_id"])
            raise
    return result


class BatchLog(logging.LoggerAdapter):
    def process(self, msg, kwargs):
        return f"[Ray batch {self.extra['batch']}] {msg}", kwargs


def execute_jobs(storage, jobs, execution):
    """Yield (input index, result, error); completion order never assigns identities."""
    if execution.backend != "ray":
        raise ValueError("Ray execution must be explicitly selected")
    if execution.publication is not None:
        jobs = [{**job, "publication": execution.publication.model_dump()} for job in jobs]
    log = BatchLog(progress_log, {"batch": uuid4().hex[:8]})
    log.info("Ray: preparing %s runs with up to %s workers (%s mode)",
             len(jobs), execution.max_parallel_runs, execution.mode)
    ray = import_module("ray")  # Serial execution never imports Ray.
    if ray.is_initialized():
        raise ValueError("Ray is already initialized; use a dedicated coordinator process")
    runtime_env = dict(execution.runtime_env)
    worker_options = {}
    if execution.mode == "local" and not runtime_env.keys() & {
            "pip", "uv", "conda", "container", "image_uri", "py_executable"}:
        # Task-level override wins over Ray's uv-run job hook, which otherwise
        # reconstructs an environment and can drop installed optional extras.
        executable = sys.executable if sys.platform == "win32" else shlex.quote(sys.executable)
        worker_options["runtime_env"] = {"py_executable": executable}
    options = dict(namespace=execution.namespace, runtime_env=runtime_env,
                   logging_level=logging.WARNING)
    if execution.mode == "local":
        options.update(address="local", num_cpus=execution.max_parallel_runs * execution.cpus_per_run,
                       include_dashboard=False)
    else:
        options["address"] = execution.address
    pending, importing = {}, {}
    ready_results = deque()
    import_pool = ThreadPoolExecutor(max_workers=execution.max_parallel_imports, thread_name_prefix="quorum-import")
    next_index = finished = succeeded = failed = incomplete = 0
    started = last_update = monotonic()
    monitor = None

    def progress():
        nonlocal last_update
        last_update = monotonic()
        elapsed = last_update - started
        eta = monitor.batch.snapshot()[1] if monitor else "learning (workers starting)"
        log.info("Ray: %s/%s runs finished (%.0f%%) | succeeded %s, failed %s, incomplete %s | "
                 "in flight %s, queued %s | importing %s/%s, awaiting import %s | elapsed %s | rough ETA %s",
                 finished, len(jobs), 100 * finished / len(jobs) if jobs else 100,
                 succeeded, failed, incomplete, len(pending), len(jobs) - next_index,
                 len(importing), execution.max_parallel_imports, len(ready_results),
                 duration(round(elapsed * 1000000)), eta,
                 extra={"activity": f"Ray: {finished}/{len(jobs)} runs finished; "
                        f"{len(pending)} in flight, {len(importing)} importing, {len(ready_results)} awaiting import"})

    def identity(index):
        job = jobs[index]
        return (f"run {job.get('run_id', index + 1)} "
                f"seed={job.get('episode', {}).get('seed', '?')} arm={job.get('arm', '?')}")

    def finish(index, result=None, error=None):
        nonlocal finished, succeeded, failed, incomplete
        finished += 1
        status = result.get("status", "completed") if result is not None else "incomplete"
        succeeded += status == "completed"
        failed += status == "failed"
        incomplete += status not in {"completed", "failed"}
        if monitor:
            monitor.batch.phase(index, status)
        log.info("[%s] %s/%s: %s%s", identity(index), index + 1, len(jobs), status,
                 f" ({error})" if error else "")
        progress()
        return index, result, error

    try:
        log.info("Ray: %s; waiting for workers to become available",
                 "starting local runtime" if execution.mode == "local" else "connecting to cluster",
                 extra={"activity": "Ray: starting workers / connecting to runtime"})
        ray.init(**options)
        pacer = shared_pacer(ray, worker_options) if any(has_paced_models(job.get("config")) for job in jobs) else None
        if jobs:
            try:
                monitor = ProgressMonitor(ray, jobs, execution.max_parallel_runs, log, worker_options)
                monitor.batch.import_parallel = execution.max_parallel_imports
            except Exception:
                log.warning("Per-run telemetry unavailable; execution will continue")
        log.info("Ray: runtime ready; preparing run inputs")
        remote = ray.remote(num_cpus=execution.cpus_per_run, max_retries=0, **worker_options)(run_worker)
        fingerprint, environment = code_fingerprint(), environment_metadata()
        started = monotonic()
        progress()
        while pending or ready_results or importing or next_index < len(jobs):
            for future in list(importing):
                if not future.done():
                    continue
                index = importing.pop(future)
                try:
                    result = future.result()
                except Exception as exc:
                    log.exception("Ray run %s import failed", jobs[index].get("run_id", index))
                    yield finish(index, error=type(exc).__name__)
                else:
                    yield finish(index, result)
            submitted = 0
            # Ready bundles stay in Ray's object store until an import slot opens.
            # Bound outstanding references while allowing another simulation wave.
            while (next_index < len(jobs) and len(pending) < execution.max_parallel_runs
                   and len(pending) + len(ready_results) < 2 * execution.max_parallel_runs):
                index = next_index
                next_index += 1
                try:
                    ref = remote.remote(jobs[index], fingerprint, environment, execution.max_result_bytes,
                                        storage.artifact_limits(),
                                        (monitor.mailbox, index) if monitor else None,
                                        {"timeout_seconds": execution.task_timeout_seconds,
                                         "recovery_root": str(storage.worker_recovery_root())}, pacer)
                    pending[ref] = (index, monotonic())
                    if monitor:
                        monitor.batch.phase(index, "starting")
                    log.info("[%s] submitted to Ray", identity(index))
                    submitted += 1
                except Exception as exc:
                    log.exception("Ray run %s failed", jobs[index].get("run_id", index))
                    yield finish(index, error=type(exc).__name__)
            if submitted:
                log.info("Ray: submitted %s runs (in flight includes waiting for worker startup)", submitted)
                progress()
            ready, _ = ray.wait(list(pending), num_returns=1, timeout=1) if pending else ([], [])
            for ref in ready:
                index, _ = pending.pop(ref)
                ready_results.append((ref, index))
                if monitor:
                    monitor.batch.phase(index, "ready for import")
            while ready_results and len(importing) < execution.max_parallel_imports:
                ref, index = ready_results.popleft()
                try:
                    log.info("[%s] collecting and storing results", identity(index),
                             extra={"activity": f"Ray: importing results — {identity(index)}"})
                    result, content = ray.get(ref)
                    if monitor:
                        monitor.batch.phase(index, "importing", result.pop("_progress", None))
                    future = import_pool.submit(ingest_result, storage, jobs[index], result, content,
                                                execution.max_result_bytes)
                    importing[future] = index
                    del result, content
                except Exception as exc:
                    log.exception("Ray run %s failed", jobs[index].get("run_id", index))
                    yield finish(index, error=type(exc).__name__)
            if not pending and importing:
                wait(importing, timeout=1, return_when=FIRST_COMPLETED)
            if monotonic() - last_update >= 10:
                progress()
            expired = [ref for ref, (_, start) in pending.items()
                       if monotonic() - start > execution.task_timeout_seconds + execution.shutdown_grace_seconds]
            if expired:
                # Imports can take minutes. Drain results that became ready while
                # importing before treating pending references as running tasks.
                completed, _ = ray.wait(list(pending), num_returns=len(pending), timeout=0)
                if completed:
                    continue
                # Workers first stop at a commit boundary and publish partial evidence.
                # Hard cancellation is only a last resort after their saving grace.
                for ref in expired:
                    index, _ = pending[ref]
                    with suppress(Exception):
                        ray.cancel(ref, force=True)
                    pending.pop(ref)
                    yield finish(index, error="RayTaskTimeout")
                while next_index < len(jobs):
                    index = next_index
                    next_index += 1
                    yield finish(index, error="RayBatchStopped")
    except Exception as exc:
        log.exception("Ray execution stopped: %s", type(exc).__name__)
        raise
    finally:
        log.info("Ray: cleaning up coordinator (%s/%s runs finished)", finished, len(jobs))
        for ref in pending:
            # A disconnected cluster must not prevent other cancellation attempts or detach.
            with suppress(Exception):
                ray.cancel(ref, force=True)
        # Never let imports outlive the storage backend owned by the caller.
        # Running imports finish atomically (or retain their failed bundles).
        import_pool.shutdown(wait=True)
        if monitor:
            with suppress(Exception):
                for index, _ in pending.values():
                    monitor.batch.phase(index, "incomplete")
                for _, index in ready_results:
                    monitor.batch.phase(index, "incomplete")
                for future, index in importing.items():
                    try:
                        result = future.result()
                    except Exception:
                        monitor.batch.phase(index, "incomplete")
                    else:
                        monitor.batch.phase(index, result.get("status", "completed"))
                for index in range(next_index, len(jobs)):
                    monitor.batch.phase(index, "incomplete")
                monitor.close()
        ray.shutdown()
        log.info("Ray: coordinator stopped", extra={"activity": "Ray: coordinator stopped"})
