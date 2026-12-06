from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.task_panels import panel_page
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import InvalidQuery, NotFound
from quorum.storage.queries import ViewRequest


def test_recorded_panels_bounded_and_replay(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        result = EngineRuns(store).execute(load_config(Path("configs/cooperative-scheduling.yaml")))
        assert result["status"] == "completed"
        explorer = ExplorerService(store)
        inspector = InspectionService(explorer)
        view = explorer.capture(ViewRequest(run_ids=[result["run_id"]]))
        page = panel_page(inspector, result["run_id"], "scheduling.schedules", view, 0, 2)["data"]
        assert page["total"] == 6 and len(page["rows"]) == 2
        assert page["panel"]["viewer"] == "schedule"
        second = panel_page(inspector, result["run_id"], "scheduling.schedules", view, 2, 2)["data"]
        assert page["rows"][0]["title"] != second["rows"][0]["title"]
        all_rows = panel_page(inspector, result["run_id"], "cooperation.submissions", view)["data"]["rows"]
        focused = panel_page(inspector, result["run_id"], "cooperation.submissions", view, 0, 2, all_rows[-1]["id"])["data"]
        assert focused["offset"] == 4 and focused["rows"][-1]["id"] == all_rows[-1]["id"]
        with pytest.raises(NotFound):
            panel_page(inspector, result["run_id"], "cooperation.submissions", view, focus="missing")
        with pytest.raises(NotFound):
            panel_page(inspector, result["run_id"], "manifest.final.json", view)
        with pytest.raises(InvalidQuery):
            panel_page(inspector, result["run_id"], "scheduling.schedules", view, 0, 500)
        with pytest.raises(NotFound):
            panel_page(inspector, "outside-view", "scheduling.schedules", view)
        assert EngineReplay(store).replay(result["run_id"])["replay_verified"]
        monkeypatch.setattr(inspector, "json_artifact", lambda *args: {"schema_version": 2})
        assert panel_page(inspector, result["run_id"], "scheduling.schedules", view)["data"]["unsupported"]
        monkeypatch.setattr(inspector, "json_artifact", lambda *args: {"schema_version": 1, "rows": [False]})
        with pytest.raises(InvalidQuery):
            panel_page(inspector, result["run_id"], "scheduling.schedules", view)
