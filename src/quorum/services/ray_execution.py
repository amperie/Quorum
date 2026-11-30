"""Bounded whole-run tasks. Only the coordinator writes the selected backend."""

import json
from contextlib import suppress
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from quorum.core.config import RunConfig
from quorum.core.recording import code_fingerprint, environment_metadata
from quorum.services.engine_runs import scientific_config
from quorum.services.progress import log
from quorum.services.run_worker import run_worker
from quorum.storage.bundle import read_bundle


def ingest_result(storage, job, result, content, limit):
    if not isinstance(content, bytes) or len(content) > limit:
        raise ValueError("Ray result exceeds configured transfer limit")
    if result["run_id"] != job["run_id"] or result["status"] not in {"completed", "failed"}:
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
        storage.import_bundle(path, key="ray-result:" + job["run_id"])
    return result


def execute_jobs(storage, jobs, execution):
    """Yield (input index, result, error); completion order never assigns identities."""
    if execution.backend != "ray":
        raise ValueError("Ray execution must be explicitly selected")
    ray = import_module("ray")  # Optional dependency; serial execution never imports Ray.
    if ray.is_initialized():
        raise ValueError("Ray is already initialized; use a dedicated coordinator process")
    options = dict(namespace=execution.namespace, runtime_env=execution.runtime_env)
    if execution.mode == "local":
        options.update(address="local", num_cpus=execution.max_parallel_runs * execution.cpus_per_run,
                       include_dashboard=False)
    else:
        options["address"] = execution.address
    pending = {}
    try:
        ray.init(**options)
        remote = ray.remote(num_cpus=execution.cpus_per_run, max_retries=0)(run_worker)
        fingerprint, environment = code_fingerprint(), environment_metadata()
        next_index = 0
        while pending or next_index < len(jobs):
            while next_index < len(jobs) and len(pending) < execution.max_parallel_runs:
                index = next_index
                next_index += 1
                try:
                    ref = remote.remote(jobs[index], fingerprint, environment, execution.max_result_bytes)
                    pending[ref] = (index, monotonic())
                except Exception as exc:
                    log.exception("Ray submission failed for run %s", jobs[index]["run_id"])
                    yield index, None, type(exc).__name__
            if not pending:
                continue
            ready, _ = ray.wait(list(pending), num_returns=1, timeout=1)
            for ref in ready:
                index, _ = pending.pop(ref)
                try:
                    result, content = ray.get(ref)
                    result = ingest_result(storage, jobs[index], result, content, execution.max_result_bytes)
                except Exception as exc:
                    log.exception("Ray execution or ingestion failed for job %s", index)
                    yield index, None, type(exc).__name__
                else:
                    yield index, result, None
            expired = [ref for ref, (_, start) in pending.items()
                       if monotonic() - start > execution.task_timeout_seconds]
            if expired:
                # Stop the batch rather than replace calls that may still be running remotely.
                for ref, (index, _) in pending.items():
                    with suppress(Exception):
                        ray.cancel(ref, force=True)
                    yield index, None, "RayTaskTimeout"
                pending.clear()
                for index in range(next_index, len(jobs)):
                    yield index, None, "RayBatchStopped"
                break
    finally:
        for ref in pending:
            # A disconnected cluster must not prevent other cancellation attempts or detach.
            with suppress(Exception):
                ray.cancel(ref, force=True)
        ray.shutdown()
