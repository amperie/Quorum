from copy import deepcopy

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import AccessDenied, Conflict, InvalidQuery
from quorum.storage.models import AccessContext, MetricDefinition, Run
from quorum.storage.queries import DiscoveryQuery, EvidenceQuery, ViewRequest
from tests.storage_contract import artifact, commit, seed


@pytest.fixture(params=["postgres_minio", "file"])
def explorer_store(request, tmp_path):
    if request.param == "postgres_minio":
        yield request.getfixturevalue("remote_backend")
    else:
        with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
            yield store


def test_discovery_search_pages_and_exact_filters(explorer_store):
    store = explorer_store
    experiment, episode, first = seed(store, name="Alpha Run")
    second = Run(experiment_id=experiment.id, episode_id=episode.id, name="ALPHA later")
    store.create_run(second, key="second")
    query = DiscoveryQuery(search="alpha", limit=1, filters={"scenario": "toy"}, sort="name")
    page = store.discover(query)
    following = store.discover(query.model_copy(update={"cursor": page.next_cursor}))
    assert {page.items[0]["id"], following.items[0]["id"]} == {first.id, second.id}
    assert following.next_cursor is None
    assert store.discover(DiscoveryQuery(kind="episodes", filters={"experiment_id": experiment.id})).items[0]["id"] == episode.id
    assert store.get_experiment(experiment.id)["id"] == experiment.id
    assert store.get_episode(episode.id)["seed"] == "1"
    with pytest.raises(Conflict):
        store.discover(query.model_copy(update={"cursor": page.next_cursor, "search": "different"}))
    commit(store, first)
    with pytest.raises(Conflict):
        store.discover(query.model_copy(update={"cursor": page.next_cursor}))


def test_empty_store_still_rejects_unknown_filters(explorer_store):
    with pytest.raises(InvalidQuery):
        explorer_store.discover(DiscoveryQuery(filters={"unknown": "value"}))
    with pytest.raises(InvalidQuery):
        explorer_store.discover(DiscoveryQuery(kind="episodes", sort="status"))


def test_scan_budget_is_checked_before_rows_are_materialized(explorer_store):
    class OversizedTable:
        def __len__(self):
            return explorer_store.config.query.max_scan_records + 1

        def values(self):
            pytest.fail('Oversized table was materialized before enforcing scan budget')

    with pytest.raises(InvalidQuery, match='scan budget'):
        explorer_store._read_rows({'runs': OversizedTable()}, 'runs')


def test_view_and_event_commit_boundaries(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    commit(store, run)
    commit(store, run, 2)
    view = store.capture_read_view(ViewRequest(run_ids=[run.id]))
    query = EvidenceQuery(kind="events", run_id=run.id, view=view, through_commit_seq=1)
    assert [e["seq"] for e in store.query_evidence(query).items] == [1]
    assert store.get_view_runs(view)[0]["last_commit_seq"] == 2
    altered = deepcopy(view)
    altered.runs[run.id].commit_hash = "changed"
    with pytest.raises(Conflict):
        store.get_view_runs(altered)
    altered = deepcopy(view)
    altered.runs[run.id].event_seq = 0
    with pytest.raises(Conflict):
        store.get_view_runs(altered)
    with pytest.raises(InvalidQuery):
        store.query_evidence(EvidenceQuery(kind="models", run_id=run.id, view=view, start_us=1))
    commit(store, run, 3)
    with pytest.raises(Conflict):
        store.query_evidence(query)


def test_artifact_scope_and_byte_budget(explorer_store):
    store = explorer_store
    experiment, episode, run = seed(store)
    owned = artifact(store, run)
    other = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_run(other, key="other")
    foreign = artifact(store, other, "foreign")
    view = store.capture_read_view(ViewRequest(run_ids=[run.id]))
    assert store.read_view_artifact(owned.id, view) == b"hello"
    with pytest.raises(AccessDenied):
        store.read_view_artifact(foreign.id, view)
    rows = store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run.id, view=view)).items
    assert len(rows) == 1 and "blob_id" not in rows[0] and "sha256" not in rows[0]
    store.config.query.max_artifact_bytes = 2
    with pytest.raises(InvalidQuery):
        store.read_view_artifact(owned.id, view)


def test_evidence_pagination_and_selection_limits(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    commit(store, run)
    commit(store, run, 2)
    view = store.capture_read_view(ViewRequest(run_ids=[run.id]))
    query = EvidenceQuery(kind="events", run_id=run.id, view=view, limit=1)
    first = store.query_evidence(query)
    second = store.query_evidence(query.model_copy(update={"cursor": first.next_cursor}))
    assert [first.items[0]["seq"], second.items[0]["seq"]] == [1, 2]
    with pytest.raises(InvalidQuery):
        store.query_evidence(query.model_copy(update={"cursor": "garbage"}))
    with pytest.raises(InvalidQuery):
        store.capture_read_view(ViewRequest(run_ids=[run.id, run.id]))
    store.config.query.max_page_size = 1
    with pytest.raises(InvalidQuery):
        store.query_evidence(query.model_copy(update={"limit": 2}))


def test_explorer_is_researcher_only(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    definition = MetricDefinition(namespace="test", name="value", version="1", code_hash="x", units="count")
    store.register_metric_definition(definition, key="metric")
    assert store.get_metric_definitions([definition.id])[0]["units"] == "count"
    store.access = AccessContext(role="public")
    for action in [store.get_public_context, lambda: store.discover(DiscoveryQuery()),
                   lambda: store.capture_read_view(ViewRequest(run_ids=[run.id])),
                   lambda: store.get_metric_definitions([definition.id])]:
        with pytest.raises(AccessDenied):
            action()


def test_lineage_captures_ancestors_and_retains_fork_cutoff(explorer_store):
    import json

    from quorum.storage.models import Checkpoint
    from quorum.storage.queries import LineageQuery
    store = explorer_store
    experiment, episode, parent = seed(store, capabilities_json={"checkpoint": True})
    batch, _ = commit(store, parent)
    manifest = artifact(store, parent, "checkpoint", json.dumps({"schema_version": 1, "artifacts": []}).encode(), kind="checkpoint_manifest")
    checkpoint = Checkpoint(run_id=parent.id, commit_seq=1, sim_time_us=1, state_hash=batch.state_hash,
                            manifest_artifact_id=manifest.id, capabilities_json={"fork": True})
    store.register_checkpoint(checkpoint, key="checkpoint")
    child = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_child_run(child, checkpoint.id, {}, key="child")
    commit(store, parent, 2)
    view = store.capture_read_view(ViewRequest(run_ids=[child.id]))
    assert set(view.runs) == {parent.id, child.id}
    edges = store.query_lineage(LineageQuery(run_id=child.id, view=view)).items
    assert edges[0]["inherited_through_seq"] == 1
    assert store.query_lineage(LineageQuery(run_id=parent.id, view=view, direction="descendants")).items[0]["child_run_id"] == child.id
    inherited = store.query_evidence(EvidenceQuery(kind="events", run_id=parent.id, view=view, through_commit_seq=edges[0]["inherited_through_seq"]))
    assert len(inherited.items) == 1
