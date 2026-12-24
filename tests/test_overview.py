import pytest

from quorum.services.overview import OverviewRequest, OverviewService
from quorum.storage.errors import Conflict, InvalidQuery
from quorum.storage.models import Experiment
from quorum.storage.queries import EvidenceQuery
from tests.test_timeline import recorded as recorded


def test_activity_summary_covers_full_run_and_filters_before_binning(recorded):
    from fastapi.testclient import TestClient

    from quorum.web.app import create_app
    from tests.test_explorer_http import TOKEN

    timeline, run, view = recorded
    service = OverviewService(timeline.explorer)
    request = OverviewRequest(run_id=run, view=view, bins=11, routine=True)
    result = service.activity(request)['data']
    assert result['total'] > 50
    assert sum(b['count'] for b in result['bins']) == result['total']
    assert any(b['count'] and b['start_us'] > 0 for b in result['bins'])
    trades = service.activity(request.model_copy(update={'event_type': 'market.trade', 'routine': False}))['data']
    assert trades['total'] == 2
    assert service.activity(request.model_copy(update={'start_us': 8000000, 'end_us': 9000000}))['data']['total'] == 0
    with TestClient(create_app(timeline.explorer, TOKEN), base_url="http://127.0.0.1") as client:
        response = client.post('/api/v1/run-activity', json=request.model_dump(mode='json'))
        assert response.status_code == 401
        response = client.post('/api/v1/run-activity', json=request.model_dump(mode='json'), headers={'Authorization': 'Bearer ' + TOKEN})
        assert response.status_code == 200
        payload = response.json()['data']
        assert payload['total'] == result['total']
        assert [{**b, 'start_us': int(b['start_us']), 'end_us': int(b['end_us'])} for b in payload['bins']] == result['bins']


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


def test_step_bins_are_pack_neutral_and_missing_decisions_are_explicit(recorded, monkeypatch):
    timeline, run, view = recorded
    service = OverviewService(timeline.explorer)
    request = OverviewRequest(run_id=run, view=view, axis_mode="steps", bins=3)
    result = service.run(request)["data"]
    assert result["decision_axis"]["steps"]
    assert result["decision_axis"]["groups"] == []
    assert len(result["bins"]) <= 3
    assert sum(b["count"] for b in result["bins"]) == result["total"]
    monkeypatch.setattr("quorum.services.overview.interpreted", lambda *args: iter(()))
    empty = service.run(request)["data"]
    assert empty["decision_axis"] == {"steps": [], "groups": []}
    assert empty["total"] == 0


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
    def no_event_rescan(query, **kwargs):
        assert query.kind != "events", "Filtering rescanned the recording"
        return original(query, **kwargs)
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


def test_shared_categories_and_pack_selected_outcomes(recorded):
    timeline, run, view = recorded
    summary = OverviewService(timeline.explorer).run(OverviewRequest(run_id=run, view=view, category="Trade"))["data"]
    assert summary["categories"] == {"Trade": 2}
    assert sum(summary["category_counts"].values()) > summary["total"]
    assert summary["presentation"]["analysis_label"] == "Executed trades"
    events = timeline.activity(EvidenceQuery(kind="events", run_id=run, view=view, filters={"analysis": "true"}))["data"]
    assert len(events) == 2
    assert all(e["presentation"]["analysis"] for e in events)
    assert all(a["first_event_us"] <= a["last_event_us"] for a in summary["agents"] if a["events"])


def test_outcome_selection_uses_pack_metadata_not_event_names(recorded, monkeypatch):
    from quorum.core.presentation import EventSummary
    from quorum.packs.market.plugin import MarketPlugin

    timeline, run, view = recorded
    monkeypatch.setattr(MarketPlugin, "event_summary", lambda self, kind, payload, config:
                        EventSummary(title="Custom observation", category="Reading", dimension="Sensor", analysis=True))
    result = OverviewService(timeline.explorer).run(OverviewRequest(run_id=run, view=view, symbol="Sensor"))["data"]
    assert result["total"] > 0
    assert result["symbols"] == ["Sensor"]
    events = timeline.activity(EvidenceQuery(kind="events", run_id=run, view=view,
                                           filters={"analysis": "true", "category": "Reading", "routine": "true"}))["data"]
    assert events
    assert any(e["type"] != "market.trade" for e in events)


@pytest.mark.parametrize("start,end", [(0, 100), (7, 7), (7, 8), (10**18, 10**18+100)])
def test_overview_bins_contain_every_assigned_timestamp(recorded, monkeypatch, start, end):
    import quorum.services.overview as overview
    timeline, run, view = recorded
    service = OverviewService(timeline.explorer)
    rows = [{"source_run_id": run, "sim_time_us": timestamp, "type": "test.event",
             "id": str(timestamp), "presentation": {"category": str(timestamp)}, "payload_json": {}}
            for timestamp in range(start, end + 1)]
    monkeypatch.setattr(overview, "interpreted", lambda *args: iter(rows))
    result = service.run(OverviewRequest(run_id=run, view=view, start_us=start, end_us=end, bins=40))["data"]
    assert result["total"] == len(rows)
    for band in result["bins"]:
        assert band["start_us"] <= band["end_us"]
        assert all(band["start_us"] <= int(timestamp) <= band["end_us"] for timestamp in band["categories"])
