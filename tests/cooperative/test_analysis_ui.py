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
    assert overview["data"]["presentation"]["timeline_progress_series"] == "cooperative.remaining_violations"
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
    assert activity["page"]["progress"]["points"] == points
    window = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        start_us=50, end_us=80, limit=50))
    assert window["page"]["progress"]["points"]
    assert all(50 <= p["time_us"] <= 80 for p in window["page"]["progress"]["points"])
    partial = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        through_commit_seq=1, limit=50))
    assert "error" in partial["page"]["progress"]
    clean = TimelineService(inspector).activity(EvidenceQuery(kind="events", run_id=run, view=view,
        filters={"routine": "false"}, limit=50))
    assert not any(row["type"].startswith("core.space_") for row in clean["data"])


def test_actual_explorer_browser(recorded, tmp_path):
    from tests.profile_cooperative_browser import inspect
    store, run = recorded
    inspect(store, run, tmp_path, verify=True)
