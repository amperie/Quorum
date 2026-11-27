import pytest

from quorum.storage.replay import ReplayAdapter
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict, IntegrityError
from quorum.storage.models import MetricDefinition, MetricResult, Run
from quorum.services.analysis import AnalysisService
from tests.storage_contract import commit, seed


@pytest.fixture
def store(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as backend:
        yield backend


def test_replay_uses_recorded_boundaries_without_provider_calls(store):
    _, _, run = seed(store)
    commit(store, run)
    commit(store, run, 2)
    replay = ReplayAdapter(store)
    assert replay.replay(run.id, 0, lambda state, record, calls: state + 1, lambda state: f"state-{state}") == 2
    with pytest.raises(IntegrityError):
        replay.replay(run.id, 0, lambda state, record, calls: state + 2, lambda state: f"state-{state}")


def test_analysis_is_episode_weighted_and_rejects_duplicates(store):
    experiment, episode, baseline = seed(store, arm="control")
    treatment = Run(experiment_id=experiment.id, episode_id=episode.id, arm="treatment")
    store.create_run(treatment, key="treatment")
    definition = MetricDefinition(namespace="toy", name="score", version="1", code_hash="h", units="points")
    store.register_metric_definition(definition, key="definition")
    for run, value in [(baseline, 5), (treatment, 3)]:
        _, receipt = commit(store, run, key="commit-" + run.id)
        metric = MetricResult(run_id=run.id, definition_id=definition.id, metric_key="score", source_commit_seq=1, value_json=value)
        store.finalize_run(run.id, "completed", expected_revision=receipt.result["revision"], metrics=[metric], key="finish-" + run.id)
    service = AnalysisService(store)
    result = service.paired_summary([(baseline.id, treatment.id)], "score")
    assert result["estimate"] == 2 and result["episode_count"] == 1
    assert result["uncertainty"] is None
    with pytest.raises(Conflict):
        service.paired_summary([(baseline.id, treatment.id)] * 2, "score")
    with pytest.raises(Conflict):
        service.paired_summary([(baseline.id, treatment.id), (treatment.id, baseline.id)], "score")
