from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import UnsupportedCapability
from quorum.storage.queries import ViewRequest


@pytest.mark.parametrize("name", ["toy", "cooperative", "market/market_space_descriptions"])
def test_critical_import_charts_jobs_and_exact_replay(tmp_path, name, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        result = EngineRuns(source).execute(load_config(Path("configs") / (name + ".yaml")))
        run_id = result["run_id"]
        bundle = tmp_path / "run.zip"
        source.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        target.publish_bundle(bundle, key="publish")
        assert not target.read_commits(run_id)
        explorer = ExplorerService(target)
        view = explorer.capture(ViewRequest(run_ids=[run_id]))
        inspector = InspectionService(explorer)
        descriptors = inspector.descriptors(run_id, view)["data"]
        original = target.read_artifact
        monkeypatch.setattr(target, "read_artifact", lambda *a: pytest.fail("Chart loaded object storage"))
        for description in descriptors["series"][:8]:
            series = inspector.series(run_id, view, description["key"])["data"]
            assert series["availability"] == "available"
        monkeypatch.setattr(target, "read_artifact", original)
        with pytest.raises(UnsupportedCapability, match="materialize"):
            EngineReplay(target).replay(run_id)
        first = target.request_archive_materialization(run_id)
        assert target.request_archive_materialization(run_id) == first
        assert target.process_archive_jobs()[0]["status"] == "succeeded"
        assert target.analysis_publication(run_id)["history"] == "materialized"
        assert EngineReplay(target).replay(run_id)["final_hash"] == result["final_hash"]


def test_legacy_backfill_uses_recorded_values(tmp_path, monkeypatch):
    from quorum.services.analysis_backfill import backfill
    from quorum.services.engine_recording import BackendRecorder

    original = BackendRecorder.__init__
    def legacy(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.analysis = None
    monkeypatch.setattr(BackendRecorder, "__init__", legacy)
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as store:
        result = EngineRuns(store).execute(load_config(Path("configs/cooperative.yaml")))
        assert store.analysis_publication(result["run_id"]) is None
        query = store.query_evidence
        def headers_only(request, **kwargs):
            if request.kind == "commits":
                assert kwargs.get("compact"), "Backfill must not expand full journal payloads"
            if request.filters.get("type") == "core.decided":
                assert kwargs.get("compact"), "Round axes must not expand observation snapshots"
            return query(request, **kwargs)
        monkeypatch.setattr(store, "query_evidence", headers_only)
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[result["run_id"]]))
        assert InspectionService(explorer).decision_axis(result["run_id"], view)["steps"]
        assert backfill(store, result["run_id"])["critical"] == "available"
        assert store.query_analysis(result["run_id"], kind="metric_definition")["items"]
        assert backfill(store, result["run_id"])["critical"] == "available"


def test_expired_archive_job_can_recover_and_failure_can_retry(tmp_path, monkeypatch):
    from tests.test_analysis_storage import document

    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        # Simulate a previously verified publication and a crashed worker lease.
        store.publish_analysis(doc["run_id"], doc)
        with store._transaction(write=True) as state:
            state["analysis_publications"][doc["run_id"]].update(archive="verified", history="archived")
        store.request_archive_materialization(doc["run_id"])
        with store._transaction(write=True) as state:
            state["archive_jobs"][doc["run_id"]].update(status="running", lease_until=0, token="expired")
        monkeypatch.setattr(store, "materialize_archive", lambda *a: (_ for _ in ()).throw(OSError("outage")))
        assert store.process_archive_jobs()[0]["status"] == "failed"
        assert store.request_archive_materialization(doc["run_id"])["status"] == "queued"
        monkeypatch.setattr(store, "materialize_archive", lambda *a: None)
        assert store.process_archive_jobs()[0]["status"] == "succeeded"
