import io
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from quorum.services.explorer import ExplorerService
from quorum.storage.errors import NotFound
from quorum.storage.models import CommitBatch, Owner
from quorum.storage.raw import records
from quorum.web.app import create_app
from tests.storage_contract import seed
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store
from tests.test_run_deletion import wait_cleanup


def crash(store, run, tmp_path, stage="recording"):
    config = tmp_path / (run.id + ".json")
    config.write_text(store.config.model_dump_json(), encoding="utf-8")
    script = """
import os, sys
from pathlib import Path
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import CommitBatch
with create_backend(StorageConfig.model_validate_json(Path(sys.argv[1]).read_text())) as s:
    id, stage = sys.argv[2:]
    with s.execution_session(id):
        with s.recording_session(id) as w:
            w.commit_transition(CommitBatch(run_id=id,seq=1,expected_revision=1,sim_time_us=0,state_hash='prefix'),key='prefix')
            if stage == 'recording':
                w.stream.write(b'{"torn":')
                w.stream.flush()
                os._exit(0)
        os._exit(0)
"""
    subprocess.run([sys.executable, "-c", script, str(config), run.id, stage], check=True, timeout=60)


@pytest.mark.parametrize("stage", ["recording", "publishing"])
def test_crash_recovery_retains_evidence_and_unblocks_delete(explorer_store, tmp_path, stage):
    store = explorer_store
    experiment, _, run = seed(store)
    crash(store, run, tmp_path, stage)
    assert store.get_run(run.id)["status"] == "running"
    original = store._raw_path(run.id).read_bytes() if stage == "recording" else None
    assert store.recover_recordings() == [{"run_id": run.id, "status": "recovered"}]
    recovered = store.get_run(run.id)
    assert recovered["status"] == "incomplete" and not recovered["recording_pending"]
    assert recovered["last_commit_seq"] == 1
    raw = next(a for a in store.list_artifacts(Owner(kind="run", id=run.id)) if a.kind == "raw_recording")
    content = store.read_artifact(raw.id)
    if original:
        assert content == original
    assert len(list(records(io.BytesIO(content)))) >= 2
    assert not store.recover_recordings()
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url="http://127.0.0.1") as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        body = {"experiment_ids": [experiment.id]}
        plan = client.post("/api/v1/experiments/delete", json=body).json()["data"]
        assert not plan["blockers"]
        response = client.post("/api/v1/experiments/delete", json=body | {"fingerprint": plan["fingerprint"]})
        assert response.status_code == 200, response.text
        wait_cleanup(client, response.json()["data"]["operation_id"])
    with pytest.raises(NotFound):
        store.get_run(run.id)


def test_live_ownership_covers_recording_and_publication(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    with store.execution_session(run.id):
        with store.recording_session(run.id) as writer:
            writer.commit_transition(CommitBatch(run_id=run.id, seq=1, expected_revision=1,
                                     sim_time_us=0, state_hash="live"), key="live")
            assert store.get_run(run.id)["status"] == "running"
            assert store.recover_recordings() == []
        assert not store.get_run(run.id)["recording_pending"]
        assert store.recover_recordings() == []
        assert store.get_run(run.id)["status"] == "running"
    store.recover_recordings()
    assert store.get_run(run.id)["status"] == "incomplete"


def test_corrupt_or_missing_evidence_is_retained_and_retryable(explorer_store, tmp_path):
    store = explorer_store
    _, _, run = seed(store)
    crash(store, run, tmp_path)
    path = store._raw_path(run.id)
    original = path.read_bytes()
    path.write_bytes(b'{}\n')
    assert store.recover_recordings()[0]["status"] == "error"
    assert path.read_bytes() == b'{}\n'
    assert store.get_run(run.id)["recording_pending"]
    assert "recovery failed" in store.deletion_blockers([run.id])[0]
    path.unlink()
    assert store.recover_recordings()[0]["status"] == "error"
    assert store.get_run(run.id)["recording_pending"]
    path.write_bytes(original)
    assert store.recover_recordings()[0]["status"] == "recovered"
    assert store.get_run(run.id)["recording_error"] is None
    assert store.deletion_blockers([run.id]) == []


def test_foreign_host_and_unowned_queued_runs_are_not_reclaimed(explorer_store, tmp_path):
    store = explorer_store
    _, _, queued = seed(store)
    assert store.recover_recordings() == []
    assert store.get_run(queued.id)["status"] == "queued"
    crash(store, queued, tmp_path)
    with store._transaction(write=True) as state:
        state["runs"][queued.id]["recording_host"] = "another-execution-host"
    assert store.recover_recordings() == []
    assert store.get_run(queued.id)["recording_pending"]


def test_app_startup_recovers_orphans_without_a_delete_request(explorer_store, tmp_path):
    store = explorer_store
    _, _, run = seed(store)
    crash(store, run, tmp_path)
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url="http://127.0.0.1"):
        deadline = time.monotonic() + 30
        while store.get_run(run.id)["status"] != "incomplete":
            assert time.monotonic() < deadline
            time.sleep(.05)
    assert not store.get_run(run.id)["recording_pending"]


def test_competing_reconcilers_do_not_publish_twice(explorer_store, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    store = explorer_store
    _, _, run = seed(store)
    crash(store, run, tmp_path)
    entered, release = Event(), Event()
    original = store._ingest_recording
    def paused(*args, **kwargs):
        entered.set()
        assert release.wait(15)
        return original(*args, **kwargs)
    monkeypatch.setattr(store, "_ingest_recording", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(store.recover_recordings)
        try:
            assert entered.wait(15)
            assert store.recover_recordings() == []
        finally:
            release.set()
        assert task.result()[0]["status"] == "recovered"
    assert len(store.read_commits(run.id)) == 1
    assert store.recover_recordings() == []


def test_terminal_status_survives_leftover_execution_marker(explorer_store):
    store = explorer_store
    _, _, run = seed(store)
    with store.recording_session(run.id) as writer:
        writer.commit_transition(CommitBatch(run_id=run.id,seq=1,expected_revision=1,
                                 sim_time_us=0,state_hash="done"),key="done")
    store.finalize_run(run.id, "completed", expected_revision=2, key="complete")
    marker = store._raw_path(run.id).with_suffix(".execution")
    marker.touch()
    store.recover_recordings()
    assert store.get_run(run.id)["status"] == "completed"
    assert not marker.exists()


def test_recovery_after_catalog_commit_before_raw_removal(explorer_store, monkeypatch):
    from pathlib import Path

    store = explorer_store
    _, _, run = seed(store)
    path = store._raw_path(run.id)
    unlink = Path.unlink
    def fail_raw_remove(self, *args, **kwargs):
        if self == path:
            raise OSError("interrupted staging cleanup")
        return unlink(self, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail_raw_remove)
        with pytest.raises(OSError, match="staging cleanup"):
            with store.recording_session(run.id) as writer:
                writer.commit_transition(CommitBatch(run_id=run.id,seq=1,expected_revision=1,
                                         sim_time_us=0,state_hash="prefix"),key="prefix")
    assert not store.get_run(run.id)["recording_pending"]
    assert path.exists()
    store.recover_recordings()
    assert store.get_run(run.id)["status"] == "incomplete"
    assert len(store.read_commits(run.id)) == 1
    assert len(store.list_artifacts(Owner(kind="run",id=run.id))) == 1
    assert not path.exists()


def test_prior_lifecycle_provenance_remains_replayable(explorer_store, monkeypatch):
    from pathlib import Path

    from quorum.core.config import load_config
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.engine_runs import EngineRuns
    from quorum.services.replay_compat import (
        previous_recovery_fingerprints,
        storage_layout_compatible,
    )

    prior = previous_recovery_fingerprints()
    assert prior and all(storage_layout_compatible(value) for value in prior)
    assert not storage_layout_compatible("unknown")
    assert not storage_layout_compatible(None)
    with monkeypatch.context() as patch:
        patch.setattr("quorum.services.engine_runs.replay_fingerprint", lambda: sorted(prior)[0])
        result = EngineRuns(explorer_store).execute(load_config(Path("configs/toy.yaml")))
    assert EngineReplay(explorer_store).replay(result["run_id"])["final_hash"] == result["final_hash"]
    monkeypatch.setattr("quorum.services.replay_compat.RECOVERY_CURRENT", "unreviewed")
    assert previous_recovery_fingerprints() == set()
