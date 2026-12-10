from pathlib import Path

from quorum.core.config import load_config
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.storage.queries import ViewRequest


def test_remote_serial_publication_and_recovery(remote_backend):
    store = remote_backend
    result = EngineRuns(store).execute(load_config(Path("configs/cooperative.yaml")))
    run_id = result["run_id"]
    assert store.analysis_publication(run_id)["history"] == "archived"
    assert not store.read_commits(run_id)
    explorer = ExplorerService(store)
    view = explorer.capture(ViewRequest(run_ids=[run_id]))
    inspector = InspectionService(explorer)
    descriptions = inspector.descriptors(run_id, view)["data"]["series"]
    assert descriptions
    assert inspector.series(run_id, view, descriptions[0]["key"])["data"]["points"]
    store.request_archive_materialization(run_id)
    assert store.process_archive_jobs()[0]["status"] == "succeeded"
    assert EngineReplay(store).replay(run_id)["final_hash"] == result["final_hash"]
