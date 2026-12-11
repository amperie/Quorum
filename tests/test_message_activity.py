import pytest

from quorum.storage import StorageConfig, create_backend
from tests.test_analysis_storage import document


def test_author_filters_apply_before_pagination_and_keep_system_separate(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        payloads = [dict(stage="source", origin=None), dict(stage="projected"),
            dict(stage="source", origin="A"), dict(stage="published", sender_id="B"),
            dict(stage="source", origin="A")]
        for row, payload in zip(doc["records"], payloads):
            row.update(kind="communication", payload=payload)
        store.publish_analysis(doc["run_id"], doc)
        first = store.query_analysis(doc["run_id"], kind="communication", publication_authors=("A", "B"), limit=1)
        assert first["items"][0]["time_us"] == 2
        second = store.query_analysis(doc["run_id"], kind="communication", publication_authors=("A", "B"), limit=1, after=first["next_cursor"])
        assert second["items"][0]["time_us"] == 3
        updates = store.query_analysis(doc["run_id"], kind="communication", excluded_authors=("A", "B"), publication_stages=("source", "published"))
        assert [row["time_us"] for row in updates["items"]] == [0]
        assert not store.query_analysis(doc["run_id"], publication_authors=())["items"]


def test_sql_filters_use_message_author_and_preserve_null_system_sources():
    pytest.importorskip("psycopg")
    from quorum.storage.sql_table import SQLTable

    class Connection:
        def execute(self, query, params):
            statement = query.as_string()
            assert "coalesce(nullif(data->'payload'->>'origin',''), data->'payload'->>'sender_id', '')" in statement
            assert "NOT (" in statement
            assert "data->'payload'->>'stage'" in statement
            assert params == [0, ["A"], ["source"], 25]
            return []

    assert SQLTable(Connection(), "analysis_records").analysis_page(
        {"excluded_authors": {"A"}, "publication_stages": {"source"}}, 0, None, None, 25) == []
