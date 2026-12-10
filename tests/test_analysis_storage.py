from copy import deepcopy

import pytest

from quorum.storage.errors import AccessDenied, Conflict, InvalidQuery
from quorum.storage.models import AccessContext
from tests.storage_contract import commit, seed
from tests.test_explorer_storage import explorer_store as explorer_store


def document(store):
    _, _, run = seed(store)
    commit(store, run)
    saved = store.get_run(run.id)
    return dict(version=1, run_id=run.id, source_commit_seq=saved["last_commit_seq"],
        source_commit_hash=saved["last_commit_hash"], records=[dict(namespace="example", kind="action",
            entity_id=str(i), time_us=i, source_commit_seq=1, payload={"value": i}) for i in range(5)],
        metrics=[dict(metric_key="example.score", time_us=i, source_commit_seq=1, value=i) for i in range(5)])


def test_publication_retry_and_bounded_pages(explorer_store):
    store = explorer_store
    doc = document(store)
    first = store.publish_analysis(doc["run_id"], doc)
    assert store.publish_analysis(doc["run_id"], doc) == first
    page = store.query_analysis(doc["run_id"], start_us=1, end_us=3, limit=2)
    assert [r["time_us"] for r in page["items"]] == [1, 2]
    assert [r["time_us"] for r in store.query_analysis(doc["run_id"], end_us=3,
        after=page["next_cursor"], limit=2)["items"]] == [3]
    assert first["archive"] == "pending" and first["history"] == "materialized"
    changed = deepcopy(doc)
    changed["metrics"][0]["value"] = 99
    with pytest.raises(Conflict):
        store.publish_analysis(doc["run_id"], changed)


def test_publication_validation_privacy_and_deletion(explorer_store):
    store = explorer_store
    doc = document(store)
    broken = deepcopy(doc)
    broken["records"][0]["source_commit_seq"] = 100
    with pytest.raises(InvalidQuery):
        store.publish_analysis(doc["run_id"], broken)
    assert store.analysis_publication(doc["run_id"]) is None
    store.publish_analysis(doc["run_id"], doc)
    store.access = AccessContext(role="agent", subject_id="A")
    with pytest.raises(AccessDenied):
        store.query_analysis(doc["run_id"])
    store.access = AccessContext()
    store.finalize_run(doc["run_id"], "completed", expected_revision=store.get_run(doc["run_id"])["revision"],
                       metrics=[], required_artifacts=[], key="finish")
    store.delete_run(doc["run_id"], key="delete-analysis")
    store.process_pending_operations()
    with store._transaction() as state:
        assert not state["analysis_records"] and not state["metric_samples"]
