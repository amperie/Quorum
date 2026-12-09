import json
from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.runner import build_engine
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Owner, uid


@pytest.fixture
def storage(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        yield storage


def test_existing_toy_lifecycle_persists_original_results(storage):
    config = load_config(Path("configs/toy.yaml"))
    result = EngineRuns(storage).execute(config)
    assert result["status"] == "completed"
    assert result["final_hash"] == build_engine(config).run().final_hash
    run = storage.get_run(result["run_id"])
    assert "recording_path" not in run["config_json"]["engine"]
    artifacts = {a.logical_name: a.id for a in storage.list_artifacts(Owner(kind="run", id=run["id"]))}
    assert storage.get_artifact(artifacts["summary.md"]).media_type == "text/markdown"
    manifest = json.loads(storage.read_artifact(artifacts["manifest.final.json"]))
    assert manifest["model_count"] == 3
    assert storage.read_state(run["id"])[0]["kind"] == "engine_snapshot"
    metrics = {m["metric_key"]: m["value_json"] for m in storage.read_metrics(run["id"])}
    assert metrics["balance_a"] == 3 and metrics["balance_b"] == 2
    # Reuse stable metric definitions across a separate service instance/run.
    assert EngineRuns(storage).execute(config)["status"] == "completed"


def test_failed_engine_is_finalized_as_failed(storage):
    data = load_config(Path("configs/toy.yaml")).model_dump()
    data["engine"]["max_events"] = 1
    result = EngineRuns(storage).execute(RunConfig.model_validate(data))
    assert result["status"] == storage.get_run(result["run_id"])["status"] == "failed"


def test_failed_required_artifact_never_marks_run_completed(storage, monkeypatch):
    from quorum.storage.raw import RawRunWriter
    original = RawRunWriter.put_artifact
    def fail(self, spec, content, *, key):
        if spec.logical_name == "result.json":
            raise OSError("failed result publication")
        return original(self, spec, content, key=key)
    monkeypatch.setattr(RawRunWriter, "put_artifact", fail)
    run_id = uid()
    with pytest.raises(OSError):
        EngineRuns(storage).execute(load_config(Path("configs/toy.yaml")), run_id=run_id)
    assert not storage.has_pending_recording(run_id)
    assert storage.get_run(run_id)["status"] == "incomplete"


def test_storage_outage_stops_execution_and_retains_boundary(storage, monkeypatch):
    from quorum.storage.raw import RawRunWriter
    original = RawRunWriter.commit_transition
    def fail(self, batch, *, key):
        if batch.seq > 1:
            raise OSError("offline")
        return original(self, batch, key=key)
    monkeypatch.setattr(RawRunWriter, "commit_transition", fail)
    run_id = uid()
    from quorum.storage.errors import Unavailable
    with pytest.raises(Unavailable):
        EngineRuns(storage).execute(load_config(Path("configs/toy.yaml")), run_id=run_id)
    assert storage.get_run(run_id)["status"] == "incomplete"
    assert len(storage.read_commits(run_id)) == 1


def test_new_runs_work_after_store_transfer(storage, tmp_path):
    config = load_config(Path("configs/toy.yaml"))
    EngineRuns(storage).execute(config)
    bundle = tmp_path / "transfer.zip"
    storage.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "destination"})) as destination:
        destination.import_bundle(bundle, key="cutover")
        assert EngineRuns(destination).execute(config)["status"] == "completed"


@pytest.mark.parametrize("phase", ["projection", "finalize"])
def test_keyboard_interrupt_preserves_evidence_and_releases_execution(storage, monkeypatch, phase):
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt()
    if phase == "projection":
        from quorum.services.projections import ProjectionBuilder
        monkeypatch.setattr(ProjectionBuilder, "finish", interrupt)
    else:
        original = storage.finalize_run
        def finalize(run_id, status, **kwargs):
            if status == "completed":
                interrupt()
            return original(run_id, status, **kwargs)
        monkeypatch.setattr(storage, "finalize_run", finalize)
    id = uid()
    with pytest.raises(KeyboardInterrupt):
        EngineRuns(storage).execute(load_config(Path("configs/toy.yaml")), run_id=id)
    assert storage.get_run(id)["status"] == "incomplete"
    assert not storage.has_pending_recording(id)
    assert storage.read_commits(id)
    assert not storage._raw_path(id).with_suffix(".execution").exists()
