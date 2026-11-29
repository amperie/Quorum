import pytest

from quorum.services.overview import OverviewRequest, OverviewService
from quorum.storage.errors import Conflict, InvalidQuery
from quorum.storage.models import Experiment
from quorum.storage.queries import EvidenceQuery
from tests.test_timeline import recorded as recorded


def test_overview_bins_cohorts_filters_and_large_history(recorded):
    timeline, run, view = recorded
    timeline.inspector.limits["max_event_range"] = 1
    service = OverviewService(timeline.explorer)
    result = service.run(OverviewRequest(run_id=run, view=view, bins=10))["data"]
    assert sum(b["count"] for b in result["bins"]) == result["total"]
    assert len(result["agents"]) == 3
    assert {g["name"] for g in result["cohorts"]} == {"scripted", "model"}
    assert result["symbols"] == ["ACME"]
    assert result["model_failures"] == 0
    query = EvidenceQuery(kind="events", run_id=run, view=view, filters={"participant": "ai_buyer", "category": "Trade"})
    assert timeline.activity(query)["page"]["total_matches"] == 1
    selected = service.run(OverviewRequest(run_id=run, view=view, participant="ai_buyer", symbol="ACME"))["data"]
    assert selected["categories"]["Trade"] == 1
    assert selected["total"] < result["total"]


def test_overview_ranges_and_pinned_revision(recorded):
    timeline, run, view = recorded
    service = OverviewService(timeline.explorer)
    empty = service.run(OverviewRequest(run_id=run, view=view, start_us=8000000, end_us=9000000))["data"]
    assert empty["total"] == 0
    with pytest.raises(InvalidQuery):
        service.run(OverviewRequest(run_id=run, view=view, start_us=6, end_us=5))
    timeline.store.create_experiment(Experiment(name="mutation", scenario="market"), key="mutation")
    with pytest.raises(Conflict):
        service.run(OverviewRequest(run_id=run, view=view))


def test_activity_descending_and_pagination(recorded):
    service, run, view = recorded
    query = EvidenceQuery(kind="events", run_id=run, view=view, filters={"category": "Trade"}, limit=1, descending=True)
    first = service.activity(query)
    assert first["data"][0]["sim_time_us"] == 4000000
    second = service.activity(query.model_copy(update={"cursor": first["page"]["next_cursor"]}))
    assert second["data"][0]["sim_time_us"] == 3000000
    assert "payload_json" not in first["data"][0]


def test_overview_and_activity_reuse_compact_pinned_index(recorded, monkeypatch):
    timeline, run, view = recorded
    overview = OverviewService(timeline.explorer)
    overview.run(OverviewRequest(run_id=run, view=view))
    original = timeline.store.query_evidence
    def no_event_rescan(query):
        assert query.kind != "events", "Filtering rescanned the recording"
        return original(query)
    monkeypatch.setattr(timeline.store, "query_evidence", no_event_rescan)
    assert overview.run(OverviewRequest(run_id=run, view=view, symbol="ACME"))["data"]["total"] > 0
    page = timeline.activity(EvidenceQuery(kind="events", run_id=run, view=view, filters={"category": "Trade"}))
    assert len(page["data"]) == 2


def test_overview_scan_budget_and_http_auth(recorded):
    from fastapi.testclient import TestClient

    from quorum.web.app import create_app
    service, run, view = recorded
    client = TestClient(create_app(service.explorer, "x" * 32), base_url="http://localhost")
    body = OverviewRequest(run_id=run, view=view).model_dump(mode="json")
    assert client.post("/api/v1/run-overview", json=body).status_code == 401
    response = client.post("/api/v1/run-overview", json=body, headers={"Authorization": "Bearer " + "x" * 32})
    assert response.status_code == 200
    assert len(response.json()["data"]["bins"]) <= 40
    overview = OverviewService(service.explorer)
    overview.inspector.limits["max_scan_records"] = 1
    with pytest.raises(InvalidQuery, match="scan budget"):
        overview.run(OverviewRequest(run_id=run, view=view))
