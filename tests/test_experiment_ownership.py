"""Experiment isolation, lossless backfill, restartable deletion on both backends."""
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.core.models import FakeAdapter
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.storage.backfill import compact_run
from quorum.storage.errors import DependencyConflict, NotFound, Unavailable
from quorum.storage.models import ArtifactSpec, Episode, Experiment, Owner, Run
from tests.storage_contract import commit
from tests.test_explorer_storage import explorer_store as explorer_store


def new_run(store, name):
    experiment = Experiment(name=name, scenario="toy")
    episode = Episode(experiment_id=experiment.id, episode_key="one", seed="1")
    run = Run(experiment_id=experiment.id, episode_id=episode.id)
    for method, row in ((store.create_experiment, experiment), (store.create_episode, episode), (store.create_run, run)):
        method(row, key=row.id)
    return experiment, run


def drain(store, receipt):
    for _ in range(100):
        store.process_pending_operations()
        if store.deletion_progress(receipt.operation_id)[0]["state"] == "succeeded":
            return
    pytest.fail("Deletion did not finish")


def test_identical_evidence_is_owned_independently_and_delete_survives_restart(explorer_store):
    store = explorer_store
    experiments, runs, artifacts = [], [], []
    payload = {"type": "shared-shape", "version": 1, "fields": {"text": "unchanged" * 500}}
    for name in ("remove", "keep"):
        experiment, run = new_run(store, name)
        experiments.append(experiment)
        runs.append(run)
        commit(store, run, key=run.id + ":commit", record_json=payload)
        spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="same.txt")
        store.put_artifact(spec, b"identical bytes", key=spec.id)
        artifacts.append(store.get_artifact(spec.id))
    assert artifacts[0].blob_id != artifacts[1].blob_id
    with store._transaction() as state:
        for artifact, experiment in zip(artifacts, experiments):
            blob = state["blobs"][artifact.blob_id]
            assert blob["experiment_id"] == experiment.id
            assert blob["object_key"].startswith(f"experiments/{experiment.id}/runs/")
        assert {n["experiment_id"] for n in state["record_payloads"].values()} == {e.id for e in experiments}
    dependency = ArtifactSpec(owner=Owner(kind="run", id=runs[1].id), logical_name="foreign", dependencies=[artifacts[0].id])
    with pytest.raises(DependencyConflict):
        store.put_artifact(dependency, b"foreign", key=dependency.id)
    receipt = store.delete_experiment(experiments[0].id, key="remove-one")
    store.close()
    store.open()
    drain(store, receipt)
    with pytest.raises(NotFound):
        store.get_experiment(experiments[0].id)
    assert store.read_artifact(artifacts[1].id) == b"identical bytes"
    assert store.read_commits(runs[1].id)[0]["record_json"] == payload
    with store._transaction() as state:
        assert not any(n.get("experiment_id") == experiments[0].id for n in state["record_payloads"].values())


def test_backfill_keeps_all_bytes_replay_and_requests_without_duplicate_payloads(explorer_store, monkeypatch, tmp_path):
    from quorum.storage.raw import RawRunWriter
    store = explorer_store
    original_put, original_view = RawRunWriter.put_artifact, RawRunWriter.put_artifact_view
    evidence = {}
    def put(writer, spec, content, *, key):
        evidence[spec.id] = content
        return original_put(writer, spec, content, key=key)
    def legacy_view(writer, spec, source_id, offset, size_bytes, checksum, *, key):
        return put(writer, spec, evidence[source_id][offset:offset + size_bytes], key=key)
    monkeypatch.setattr(RawRunWriter, "put_artifact", put)
    monkeypatch.setattr(RawRunWriter, "put_artifact_view", legacy_view)
    store.config.artifacts.chunk_enabled = False
    outcome = EngineRuns(store).execute(load_config(Path("configs/toy.yaml")))
    monkeypatch.setattr(RawRunWriter, "put_artifact", original_put)
    monkeypatch.setattr(RawRunWriter, "put_artifact_view", original_view)
    run_id = outcome["run_id"]
    before = {a.id: store.read_artifact(a.id) for a in store.list_artifacts(Owner(kind="run", id=run_id))}
    store.config.artifacts.chunk_enabled = True
    result = compact_run(store, run_id)
    assert result["requests_deduplicated"] > 0
    for call in store.read_model_calls(run_id):
        request = store.get_artifact(call["request_artifact_id"])
        response = store.get_artifact(call["response_artifact_id"])
        assert request.storage_projection is not None and request.blob_id == response.blob_id
    assert all(store.read_artifact(identity) == content for identity, content in before.items())
    monkeypatch.setattr(FakeAdapter, "complete", lambda *a: pytest.fail("Replay called provider"))
    assert EngineReplay(store).replay(run_id)["final_hash"] == outcome["final_hash"]
    store.process_pending_operations()
    bundle = tmp_path / "compacted.zip"
    store.export_bundle(bundle)
    from quorum.storage import StorageConfig, create_backend
    with create_backend(StorageConfig(file={"root": tmp_path / "restored"})) as restored:
        restored.import_bundle(bundle, key="restored")
        assert all(restored.read_artifact(identity) == content for identity, content in before.items())
        assert EngineReplay(restored).replay(run_id)["final_hash"] == outcome["final_hash"]
        for call in restored.read_model_calls(run_id):
            request = restored.get_artifact(call["request_artifact_id"])
            response = restored.get_artifact(call["response_artifact_id"])
            assert request.storage_projection and request.blob_id == response.blob_id
        restored.export_bundle(tmp_path / "restored-export.zip")
        restored.import_bundle(bundle, key="restored")
        assert all(restored.read_artifact(identity) == content for identity, content in before.items())


def test_backfill_publication_failure_keeps_original_evidence(explorer_store, monkeypatch):
    store = explorer_store
    _, run = new_run(store, "failed-backfill")
    spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="original")
    store.put_artifact(spec, b"unaltered", key=spec.id)
    store.finalize_run(run.id, "incomplete", expected_revision=store.get_run(run.id)["revision"], key="finish")
    blob = store.get_artifact(spec.id).blob_id
    def fail(*args): raise Unavailable("interrupted publication")
    monkeypatch.setattr(store, "_publish_recording_blob", fail)
    with pytest.raises(Unavailable):
        compact_run(store, run.id)
    assert store.get_artifact(spec.id).blob_id == blob
    assert store.read_artifact(spec.id) == b"unaltered"


def test_experiment_prefix_cleanup_removes_orphans_and_retries(explorer_store, monkeypatch):
    from hashlib import sha256

    from quorum.storage.models import uid
    store = explorer_store
    removed, _ = new_run(store, "orphan-remove")
    kept, _ = new_run(store, "orphan-keep")
    blobs = []
    for experiment in (removed, kept):
        content = b"unpublished bytes"
        blob = {"id": uid(), "object_key": f"experiments/{experiment.id}/orphan",
            "sha256": sha256(content).hexdigest(), "size_bytes": len(content), "encoding": "identity",
            "stored_size_bytes": len(content)}
        store._publish_recording_blob(blob, content)
        blobs.append(blob)
    receipt = store.delete_experiment(removed.id, key="orphan-delete")
    original = store._delete_experiment_prefix
    def unavailable(*args):
        raise Unavailable("prefix temporarily unavailable")
    monkeypatch.setattr(store, "_delete_experiment_prefix", unavailable)
    store.process_pending_operations()
    assert store.deletion_progress(receipt.operation_id)[0]["state"] == "pending"
    monkeypatch.setattr(store, "_delete_experiment_prefix", original)
    drain(store, receipt)
    assert store._read_blob(blobs[1]) == b"unpublished bytes"
    from quorum.storage.errors import IntegrityError
    with pytest.raises((IntegrityError, Unavailable)):
        store._read_blob(blobs[0])


def test_sql_rejects_cross_experiment_record_references(remote_backend):
    from quorum.storage.errors import Conflict
    from quorum.storage.references import REF
    store = remote_backend
    left, first = new_run(store, "left")
    right, second = new_run(store, "right")
    payload = {"type": "record", "version": 1, "fields": {"large": "x" * 1000}}
    commit(store, first, key="first-commit", record_json=payload)
    commit(store, second, key="second-commit", record_json=payload)
    with store._transaction() as state:
        foreign = next(n["id"] for n in state["record_payloads"].values() if n["experiment_id"] == right.id)
    with pytest.raises(Conflict):
        with store._transaction(write=True) as state:
            row = next(c for c in state["run_commits"].values() if c["run_id"] == first.id)
            row["record_json"] = {REF: foreign}
    assert store.read_commits(first.id)[0]["record_json"] == payload


def test_pre_layout_recorder_replays_only_while_bridge_is_pinned(explorer_store, monkeypatch):
    from quorum.services import engine_runs
    from quorum.services.replay_compat import previous_layout_fingerprint, storage_layout_compatible
    source = Path("tests/fixtures/engine_recorder_before_artifact_views.txt").read_text()
    namespace = {"__name__": "legacy_recorder"}
    exec(compile(source, "legacy_recorder", "exec"), namespace)
    previous = previous_layout_fingerprint()
    if previous is None:
        # A later recorder edit intentionally retires this exact compatibility bridge.
        # Reconstruct its old candidate only to prove production still rejects it.
        with monkeypatch.context() as patch:
            patch.setattr("quorum.services.replay_compat.CURRENT", {})
            retired = previous_layout_fingerprint()
        assert retired and not storage_layout_compatible(retired)
        return
    assert storage_layout_compatible(previous)
    assert storage_layout_compatible(previous_layout_fingerprint(windows=True))
    assert not storage_layout_compatible("0" * 64)
    assert not storage_layout_compatible([])
    with monkeypatch.context() as patch:
        patch.setattr(engine_runs, "BackendRecorder", namespace["BackendRecorder"])
        patch.setattr(engine_runs, "replay_fingerprint", lambda: previous)
        result = EngineRuns(explorer_store).execute(load_config(Path("configs/toy.yaml")))
    monkeypatch.setattr(FakeAdapter, "complete", lambda *a: pytest.fail("Replay called provider"))
    assert EngineReplay(explorer_store).replay(result["run_id"])["final_hash"] == result["final_hash"]
    compact_run(explorer_store, result["run_id"])
    assert EngineReplay(explorer_store).replay(result["run_id"])["final_hash"] == result["final_hash"]


def test_artifact_views_preserve_bytes_access_and_independent_lifetime(explorer_store):
    from hashlib import sha256

    from quorum.storage.errors import Conflict, IntegrityError
    store = explorer_store
    _, run = new_run(store, "views")
    source = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="response")
    store.put_artifact(source, b"prefix REQUEST suffix", key=source.id)
    view = ArtifactSpec(owner=source.owner, logical_name="request")
    checksum = sha256(b"REQUEST").hexdigest()
    with pytest.raises(IntegrityError):
        store.put_artifact_view(view, source.id, 6, 7, checksum, key="bad-window")
    public = view.model_copy(update={"access_class": "public"})
    with pytest.raises(Conflict):
        store.put_artifact_view(public, source.id, 7, 7, sha256(b"REQUEST").hexdigest(), key="bad-access")
    store.put_artifact_view(view, source.id, 7, 7, checksum, key="view")
    assert store.read_artifact(view.id) == b"REQUEST"
    store.delete_artifact(source.id, key="source-delete")
    store.process_pending_operations()
    assert store.read_artifact(view.id) == b"REQUEST"


def test_bundle_cannot_import_background_deletion_jobs(explorer_store, tmp_path):
    import json
    from zipfile import ZipFile

    from quorum.storage.errors import IntegrityError
    store = explorer_store
    experiment, run = new_run(store, "keep-import-safe")
    commit(store, run, key="safe-commit")
    original, corrupt = tmp_path / "original.zip", tmp_path / "corrupt.zip"
    store.export_bundle(original)
    with ZipFile(original) as source, ZipFile(corrupt, "w") as target:
        for name in source.namelist():
            content = source.read(name)
            if name == "manifest.json":
                manifest = json.loads(content)
                operation = next(iter(manifest["tables"]["operations"].values()))
                operation.update(kind="delete", state="pending", result={"prefixes": [experiment.id]})
                content = json.dumps(manifest).encode()
            target.writestr(name, content)
    with pytest.raises(IntegrityError, match="completed commit"):
        store.import_bundle(corrupt, key="unsafe-import")
    assert store.get_experiment(experiment.id)
    assert store.read_commits(run.id)


def test_large_owned_experiment_deletion_is_queued_and_releases_between_batches(remote_backend):
    from uuid import uuid4

    from psycopg.types.json import Jsonb

    from quorum.storage import create_backend
    store = remote_backend
    experiment, run = new_run(store, "large-owned")
    payload = {"type": "record", "version": 1, "fields": {"large": "x" * 1000}}
    commit(store, run, key="large-commit", record_json=payload)
    with store._transaction(write=True) as state:
        conn = state["events"].conn
        template = conn.execute("SELECT data FROM events WHERE run_id=%s", (run.id,)).fetchone()[0]
        root = conn.execute("SELECT data->'record_json' FROM run_commits WHERE run_id=%s", (run.id,)).fetchone()[0]
        with conn.cursor().copy("COPY events(id,data) FROM STDIN") as copy:
            for index in range(20000):
                identity = str(uuid4())
                copy.write_row((identity, Jsonb({**template, "id": identity, "seq": index + 2,
                    "record_encoding": 1, "payload_json": root})))
    receipt = store.delete_experiment(experiment.id, key="large-owned-delete")
    assert store.deletion_progress(receipt.operation_id)[0]["phase"] == "database"
    with store._transaction() as state:
        assert state["events"].conn.execute("SELECT count(*) FROM events").fetchone()[0] == 20001
    store._process_experiment_deletions(limit=1)
    with create_backend(store.config) as other:
        kept, _ = new_run(other, "unblocked-between-batches")
        assert other.get_experiment(kept.id)
    drain(store, receipt)
    with store._transaction() as state:
        conn = state["events"].conn
        assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM record_payloads").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM record_payload_links").fetchone()[0] == 0


def test_malformed_record_scope_fails_as_integrity_error():
    from quorum.storage.errors import IntegrityError
    from quorum.storage.references import RecordPool
    pool = RecordPool()
    value = pool.encode({"type": "record", "version": 1, "fields": {"text": "x" * 300}})
    next(iter(pool.nodes.values()))["experiment_id"] = []
    with pytest.raises(IntegrityError, match="experiment ownership"):
        pool.decode(value)


def test_import_compaction_failure_can_retry_without_losing_evidence(explorer_store, tmp_path, monkeypatch):
    from quorum.storage import StorageConfig, create_backend
    bundle = tmp_path / "retry-import.zip"
    with create_backend(StorageConfig(file={"root": tmp_path / "import-source"})) as source:
        _, run = new_run(source, "import-retry")
        spec = ArtifactSpec(owner=Owner(kind="run", id=run.id), logical_name="evidence.txt")
        source.put_artifact(spec, b"original evidence", key=spec.id)
        source.finalize_run(run.id, "incomplete", expected_revision=source.get_run(run.id)["revision"], key="close")
        source.export_bundle(bundle)
    store = explorer_store
    publish = store._publish_recording_blob
    with monkeypatch.context() as patch:
        def fail(blob, content):
            if blob.get("chunk_format"):
                raise Unavailable("compaction interrupted")
            return publish(blob, content)
        patch.setattr(store, "_publish_recording_blob", fail)
        with pytest.raises(Unavailable, match="compaction interrupted"):
            store.import_bundle(bundle, key="retry-compaction")
    assert store.read_artifact(spec.id) == b"original evidence"
    assert store.import_bundle(bundle, key="retry-compaction").state == "succeeded"
    assert store.get_artifact(spec.id).storage_slice is not None
    assert store.read_artifact(spec.id) == b"original evidence"
    store.export_bundle(tmp_path / "retry-export.zip")
