"""One isolated run per task, returning portable evidence to the coordinator."""

from pathlib import Path
from tempfile import mkdtemp
from time import monotonic

from quorum.core.config import RunConfig
from quorum.core.extensions import load_plugin
from quorum.core.model_routing import pacing_scope
from quorum.core.recording import code_fingerprint, durable_json, environment_metadata
from quorum.services.engine_runs import EngineRuns
from quorum.services.model_pacing import RayPacer
from quorum.services.progress import log
from quorum.services.run_progress import worker_progress
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Episode, Experiment


def run_worker(job, fingerprint, environment, max_result_bytes, artifact_limits=None, progress=None, limits=None, pacer=None):
    with pacing_scope(RayPacer(pacer) if pacer is not None else None), worker_progress(progress) as reporter:
        result, content = _run_worker(job, fingerprint, environment, max_result_bytes, artifact_limits, limits)
        if reporter is not None:
            reporter.update({"phase": "ready for import"})
            result["_progress"] = reporter.snapshot()
        return result, content


def _run_worker(job, fingerprint, environment, max_result_bytes, artifact_limits=None, limits=None):
    if code_fingerprint() != fingerprint:
        raise ValueError("Ray worker code differs from the coordinator")
    actual = environment_metadata()
    if any(actual[key] != environment[key] for key in ("python", "rng", "dependencies")):
        raise ValueError("Ray worker runtime differs from the coordinator")
    if load_plugin(job["config"]["scenario"]).provenance() != job["implementation"]:
        raise ValueError("Ray worker scenario pack differs from the coordinator")
    limits = limits or {}
    deadline = monotonic() + limits["timeout_seconds"] if "timeout_seconds" in limits else None
    recovery_root = Path(limits.get("recovery_root", "data/recordings/ray-workers"))
    recovery_root.mkdir(parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix=job['run_id'] + '-', dir=recovery_root))
    log.info("[run %s] Durable worker evidence: %s", job['run_id'], root.resolve())
    try:
        config = StorageConfig(file={"root": root / "store"}, recording={"root": root / "recordings"},
                               artifacts=artifact_limits or {})
        with create_backend(config) as storage:
            experiment = Experiment.model_validate(job["experiment"])
            episode = Episode.model_validate(job["episode"])
            storage.create_experiment(experiment, key=experiment.id)
            storage.create_episode(episode, key=episode.id)
            result = EngineRuns(storage).execute(RunConfig.model_validate(job["config"]),
                run_id=job["run_id"], experiment_id=experiment.id, episode_id=episode.id, arm=job["arm"],
                should_stop=(lambda: monotonic() >= deadline) if deadline is not None else None)
            path = root / "result.zip"
            log.info("Recording: exporting result bundle", extra={"execution_progress": {"phase": "exporting"}})
            export_started = monotonic()
            storage.export_bundle(path)
            result["worker_timing"] = {"bundle_export_seconds": monotonic() - export_started}
            durable_json(root / "worker-timing.json", result["worker_timing"])
            if path.stat().st_size > max_result_bytes:
                raise ValueError(f"Ray result is {path.stat().st_size} bytes; transfer limit is {max_result_bytes} bytes")
            return result, path.read_bytes()
    except BaseException:
        log.exception("[run %s] Interrupted; recover evidence from %s", job['run_id'], root.resolve())
        raise
    # Retain successful bundles too: a coordinator/transport failure can happen
    # after this function returns. Explicit cleanup follows verified publication.
