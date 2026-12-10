"""Run against a durable local store, then publish critical rows and an archive."""
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Episode, Experiment


def execute(storage, config, **options):
    from quorum.services.engine_runs import EngineRuns

    root = Path(storage.recording_root) / "critical-runs"
    root.mkdir(parents=True, exist_ok=True)
    directory = Path(mkdtemp(prefix="run-", dir=root))
    local = StorageConfig(file={"root": directory / "store"}, artifacts=storage.artifact_limits())
    with create_backend(local) as source:
        if options.get("experiment_id") is not None:
            for model, getter, creator, identity in (
                (Experiment, storage.get_experiment, source.create_experiment, options["experiment_id"]),
                (Episode, storage.get_episode, source.create_episode, options["episode_id"]),
            ):
                row = getter(identity)
                creator(model.model_validate({k: v for k, v in row.items() if k in model.model_fields}), key=identity)
        result = EngineRuns(source).execute(config, **options)
        path = directory / "result.zip"
        source.export_bundle(path)
    started = perf_counter()
    storage.publish_bundle(path, key="critical-run:" + result["run_id"], materialize=False)
    result["timing"]["publication_seconds"] = perf_counter() - started
    # Keep the completed local bundle for recovery; explicit maintenance owns removal.
    return result
