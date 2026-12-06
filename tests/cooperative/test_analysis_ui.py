from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.overview import OverviewRequest, OverviewService
from quorum.services.timeline import TimelineService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.queries import EvidenceQuery, ViewRequest


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    with create_backend(StorageConfig(file={"root": tmp_path_factory.mktemp("cooperative-ui")})) as store:
        result = EngineRuns(store).execute(load_config(Path("configs/cooperative.yaml")))
        assert result["status"] == "completed"
        yield store, result["run_id"]


def test_compact_queries_and_analysis_filters(recorded, monkeypatch):
    store, run = recorded
    explorer = ExplorerService(store)
    view = explorer.capture(ViewRequest(run_ids=[run]))
    inspector = InspectionService(explorer)
    query = store.query_evidence
    def bounded(request, **kwargs):
        assert request.kind != "events", "overview/charts must use the compact projection, not raw events"
        return query(request, **kwargs)
    monkeypatch.setattr(store, "query_evidence", bounded)
    overview = OverviewService(explorer).run(OverviewRequest(run_id=run, view=view, routine=False))
    axis = overview["data"]["decision_axis"]
    assert axis["steps"] == [str(t) for t in range(0, 111, 10)]
    assert [g["label"] for g in axis["groups"]] == ["Task round 1", "Task round 2"]
    grouped = OverviewService(explorer).run(OverviewRequest(run_id=run, view=view, routine=False,
        axis_mode="steps"))["data"]
    assert len(grouped["bins"]) == 12
    assert sum(b["count"] for b in grouped["bins"]) == overview["data"]["total"]
    filtered = OverviewService(explorer).run(OverviewRequest(run_id=run, view=view,
        axis_mode="steps", category="Evaluation", start_us=41, end_us=91))["data"]
    assert filtered["decision_axis"] == axis
    assert filtered["bins"][0]["start_us"] == 41
    assert filtered["bins"][-1]["end_us"] == 91
    activity = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        filters={"category": "Evaluation", "routine": "false"}, limit=50))
    assert len(activity["data"]) == 2
    assert all(row["presentation"]["analysis"] for row in activity["data"])
    selection = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        filters={"category": "Selection", "participant": "coordinator"}, limit=50))
    assert len(selection["data"]) == 2
    assert all("then" in row["presentation"]["fields"]["Reason"] for row in selection["data"])
    points = inspector.series(run, view, "cooperative.remaining_violations")["data"]["points"]
    assert points[0]["value"] is None
    assert any(p["value"] == 1 for p in points)
    assert points[-1]["value"] == 0
    assert "progress" not in activity["page"]
    window = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        start_us=50, end_us=80, limit=50))
    assert window["data"]
    assert all(50 <= row["sim_time_us"] <= 80 for row in window["data"])
    partial = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        through_commit_seq=1, limit=50))
    assert "progress" not in partial["page"]
    clean = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        filters={"routine": "false"}, limit=50))
    assert not any(row["type"].startswith("core.space_") for row in clean["data"])


def test_actual_explorer_browser(recorded, tmp_path):
    from tests.profile_cooperative_browser import inspect
    store, run = recorded
    inspect(store, run, tmp_path, verify=True)


def test_information_stages_and_recorded_route_lineage(recorded):
    store, run = recorded
    explorer = ExplorerService(store)
    view = explorer.capture(ViewRequest(run_ids=[run]))
    timeline = TimelineService(InspectionService(explorer))
    for stage in ('published', 'delivered'):
        space = '' if stage == 'published' else 'worker_earliest'
        response = timeline.activity(EvidenceQuery(kind='events', run_id=run, view=view,
            filters={'information_stage': stage, 'space': space, 'routine': 'true'}, limit=2))
        assert response['data']
        assert all(e['information_stage'] == stage and (not space or e['presentation']['space'] == space)
                   for e in response['data'])
        if response['page']['next_cursor']:
            following = timeline.activity(EvidenceQuery(kind='events', run_id=run, view=view,
                filters={'information_stage': stage, 'space': space, 'routine': 'true'}, limit=2,
                cursor=response['page']['next_cursor']))
            assert {e['id'] for e in following['data']}.isdisjoint(e['id'] for e in response['data'])
            assert all(e['information_stage'] == stage for e in following['data'])
        if stage == 'delivered':
            detail = timeline.interaction(run, response['data'][0]['id'], view)['data']
            flow = detail['information_flow']
            assert flow['before'] is not None
            assert flow['after']['space_id'] == 'worker_earliest'
            assert flow['before']['payload'] == flow['after']['payload']
    assert not timeline.activity(EvidenceQuery(kind='events', run_id=run, view=view,
        filters={'information_stage': 'routed', 'routine': 'true'}))['data']
    publications = timeline.activity(EvidenceQuery(kind='events', run_id=run, view=view,
        filters={'information_stage': 'published', 'routine': 'true'}, limit=100))['data']
    initial = next(e for e in publications if e['type'] == 'core.space_projected')
    assert initial['presentation']['title'] == 'Information published to space'
    assert timeline.interaction(run, initial['id'], view)['data']['information_flow']['original']['origin'] is None
    window = timeline.activity(EvidenceQuery(kind='events', run_id=run, view=view,
        filters={'information_stage': 'all', 'routine': 'true'}, start_us=60, end_us=110, limit=100))
    assert window['data'] and all(60 <= e['sim_time_us'] <= 110 for e in window['data'])
    from quorum.storage.errors import InvalidQuery
    with pytest.raises(InvalidQuery):
        timeline.activity(EvidenceQuery(kind='events', run_id=run, view=view,
            filters={'information_stage': 'invented'}))
