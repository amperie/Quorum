import pytest

from quorum.storage.errors import InvalidQuery
from tests.test_analysis_storage import document
from tests.test_explorer_storage import explorer_store as explorer_store


def test_metric_ranges_versions_and_extrema(explorer_store):
    store = explorer_store
    doc = document(store)
    doc["metrics"] = [dict(metric_key="example.score", time_us=i, source_commit_seq=1,
        value=1000 if i == 35 else -1000 if i == 65 else i) for i in range(100)]
    store.publish_analysis(doc["run_id"], doc)
    result = store.query_metric_samples(doc["run_id"], "example.score", points=12)
    assert result["original_count"] == 100 and len(result["items"]) <= 12
    assert {0, 35, 65, 99} <= {row["time_us"] for row in result["items"]}
    exact = store.query_metric_samples(doc["run_id"], "example.score", start_us=30, end_us=36, points=10, exact=True)
    assert [r["value"] for r in exact["items"]] == [30, 31, 32, 33, 34, 1000, 36]
    assert not store.query_metric_samples(doc["run_id"], "example.score", metric_version="2")["items"]
    assert not store.query_metric_samples(doc["run_id"], "example.score", source_commit_seq=0)["items"]
    with pytest.raises(InvalidQuery):
        store.query_metric_samples(doc["run_id"], "example.score", points=12, exact=True)


def test_metric_missingness_and_deviations_are_not_hidden(explorer_store):
    store = explorer_store
    doc = document(store)
    doc["metrics"] = [dict(metric_key="example.score", time_us=i, source_commit_seq=1,
        value=None, missing_reason="not measured") for i in range(20)]
    store.publish_analysis(doc["run_id"], doc)
    with pytest.raises(InvalidQuery):
        store.query_metric_samples(doc["run_id"], "example.score", points=8)
    result = store.query_metric_samples(doc["run_id"], "example.score", points=20)
    assert all(row["value"] is None and row["missing_reason"] == "not measured" for row in result["items"])
