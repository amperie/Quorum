"""One isolated run per task, returning portable evidence to the coordinator."""

from pathlib import Path
from tempfile import TemporaryDirectory

from quorum.core.config import RunConfig
from quorum.core.extensions import load_plugin
from quorum.core.recording import code_fingerprint, environment_metadata
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Episode, Experiment


def run_worker(job, fingerprint, environment, max_result_bytes):
    if code_fingerprint() != fingerprint:
        raise ValueError("Ray worker code differs from the coordinator")
    actual = environment_metadata()
    if any(actual[key] != environment[key] for key in ("python", "rng", "dependencies")):
        raise ValueError("Ray worker runtime differs from the coordinator")
    if load_plugin(job["config"]["scenario"]).provenance() != job["implementation"]:
        raise ValueError("Ray worker scenario pack differs from the coordinator")
    with TemporaryDirectory(prefix="quorum-ray-") as directory:
        root = Path(directory)
        config = StorageConfig(file={"root": root / "store"}, recording={"root": root / "recordings"},
                               artifacts={"max_bundle_bytes": max_result_bytes,
                                          "max_upload_bytes": max_result_bytes})
        with create_backend(config) as storage:
            experiment = Experiment.model_validate(job["experiment"])
            episode = Episode.model_validate(job["episode"])
            storage.create_experiment(experiment, key=experiment.id)
            storage.create_episode(episode, key=episode.id)
            result = EngineRuns(storage).execute(RunConfig.model_validate(job["config"]),
                run_id=job["run_id"], experiment_id=experiment.id, episode_id=episode.id, arm=job["arm"])
            path = root / "result.zip"
            storage.export_bundle(path)
            if path.stat().st_size > max_result_bytes:
                raise ValueError("Ray result exceeds configured transfer limit")
            return result, path.read_bytes()
