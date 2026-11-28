from quorum.storage.models import ArtifactSpec, CommitBatch, Episode, Event, Experiment, Owner, Run


def seed(backend, *, experiment_scenario="toy", **run_options):
    experiment = Experiment(name="test", scenario=experiment_scenario)
    episode = Episode(experiment_id=experiment.id, episode_key="episode", seed="1")
    run = Run(experiment_id=experiment.id, episode_id=episode.id, **run_options)
    backend.create_experiment(experiment, key="experiment")
    backend.create_episode(episode, key="episode")
    backend.create_run(run, key="run")
    return experiment, episode, run


def commit(backend, run, seq=1, key=None, **options):
    current = backend.get_run(run.id)
    batch = CommitBatch(run_id=run.id, seq=seq, previous_hash=current["last_commit_hash"],
                        expected_revision=current["revision"], sim_time_us=seq, state_hash=f"state-{seq}",
                        events=[Event(sim_time_us=seq, type="tick", access_class="public")], **options)
    return batch, backend.commit_transition(batch, key=key or f"commit-{seq}")


def artifact(backend, run, name="output", content=b"hello", **options):
    spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name=name, **options)
    backend.put_artifact(spec, content, key=f"artifact-{name}")
    return spec
