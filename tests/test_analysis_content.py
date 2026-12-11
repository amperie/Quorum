import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import AccessDenied, IntegrityError
from quorum.storage.models import AccessContext, digest
from tests.test_analysis_storage import document


def test_content_dedup_scoping_and_lazy_reads(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        values = [{"messages": [{"role": "system", "content": "space descriptions"}]}, {"result": "exact"}]
        doc["contents"] = [dict(key=digest(["researcher-only", None, value]), value=value) for value in values]
        publication = store.publish_analysis(doc["run_id"], doc)
        assert store.publish_analysis(doc["run_id"], doc) == publication
        with store._transaction() as state:
            assert len(state["analysis_contents"]) == 2
            assert len({r["artifact_id"] for r in state["analysis_contents"].values()}) == 1
            assert all("value" not in r for r in state["analysis_contents"].values())
        original = store.read_artifact
        monkeypatch.setattr(store, "read_artifact", lambda *a: pytest.fail("Summary fetched detailed content"))
        assert len(store.query_analysis(doc["run_id"])["items"]) == 5
        monkeypatch.setattr(store, "read_artifact", original)
        assert store.read_analysis_content(doc["run_id"], doc["contents"][0]["key"]) == values[0]
        store.access = AccessContext(role="agent", subject_id="A")
        with pytest.raises(AccessDenied):
            store.read_analysis_content(doc["run_id"], doc["contents"][0]["key"])


def test_content_hash_is_verified(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        doc["contents"] = [dict(key="a" * 64, value="changed")]
        with pytest.raises(IntegrityError):
            store.publish_analysis(doc["run_id"], doc)
        assert store.analysis_publication(doc["run_id"]) is None


def test_important_events_paginate_and_space_filter(tmp_path):
    from quorum.services.critical_analysis import CriticalAnalysis
    from quorum.services.explorer import ExplorerService
    from quorum.storage.queries import ViewRequest

    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        for i, record in enumerate(doc["records"]):
            record.update(kind="event", space_id="public" if i < 4 else "private",
                payload={"presentation": {"routine": i < 3}})
        store.publish_analysis(doc["run_id"], doc)
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[doc["run_id"]]))
        service = CriticalAnalysis(explorer)
        first = service.page(doc["run_id"], view, kind="event", routine=False, limit=1)
        assert [r["time_us"] for r in first["data"]] == [3]
        second = service.page(doc["run_id"], view, kind="event", routine=False, limit=1, cursor=first["page"]["next_cursor"])
        assert [r["time_us"] for r in second["data"]] == [4]
        assert second["page"]["next_cursor"] is None
        filtered = service.page(doc["run_id"], view, kind="event", space_id="private")
        assert [r["time_us"] for r in filtered["data"]] == [4]


def test_sql_space_filter_uses_record_payload():
    pytest.importorskip("psycopg")
    from quorum.storage.sql_table import SQLTable

    class Connection:
        def execute(self, query, params):
            assert "data->>'space_id' = ANY(%s::text[])" in query.as_string()
            assert ["private"] in params
            return []

    assert SQLTable(Connection(), "analysis_records").analysis_page(
        {"space_id": {"private"}}, 0, None, None, 25) == []


def test_timeline_combines_model_calls_and_uses_recorded_rounds(tmp_path):
    from quorum.services.critical_analysis import CriticalAnalysis
    from quorum.services.explorer import ExplorerService
    from quorum.services.inspection import InspectionService
    from quorum.storage.queries import ViewRequest

    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        for i, row in enumerate(doc["records"]):
            row.update(kind="model_call" if i % 2 else "event", time_us=i * 7000000,
                payload={"type": "core.decided", "presentation": {"routine": False}})
        store.publish_analysis(doc["run_id"], doc)
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[doc["run_id"]]))
        page = CriticalAnalysis(explorer).page(doc["run_id"], view, kind="timeline", limit=2)
        assert [r["kind"] for r in page["data"]] == ["event", "model_call"]
        assert page["page"]["next_cursor"]
        assert InspectionService(explorer).decision_axis(doc["run_id"], view)["steps"] == ["0", "14000000", "28000000"]
