"""Single-run adapter for the same whole-run Ray execution boundary."""

from quorum.core.extensions import load_plugin
from quorum.services.engine_runs import scientific_config
from quorum.services.ray_execution import execute_jobs
from quorum.storage.models import Episode, Experiment, uid


def execute_run(storage, config, execution):
    if execution.backend != "ray":
        raise ValueError("Ray execution must be explicitly selected")
    inputs = scientific_config(config)
    experiment = Experiment(name="run-" + config.run_id, scenario=config.scenario, config_json=inputs)
    episode = Episode(experiment_id=experiment.id, episode_key=config.episode_id, seed=str(config.engine.seed))
    storage.create_experiment(experiment, key=experiment.id)
    storage.create_episode(episode, key=episode.id)
    job = dict(config=inputs, run_id=uid(), arm="default",
               implementation=load_plugin(config.scenario).provenance(),
               experiment=experiment.model_dump(), episode=episode.model_dump())
    outcomes = list(execute_jobs(storage, [job], execution))
    _, result, error = outcomes[0]
    return result or dict(run_id=job["run_id"], status="incomplete", error=error)
