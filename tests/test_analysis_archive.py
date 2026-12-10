import json
from types import SimpleNamespace

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.archive import ANALYSIS_ARTIFACT
from quorum.storage.errors import Conflict
from tests.storage_contract import artifact
from tests.test_analysis_storage import document


def test_archive_publication_retry_and_materialization(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        doc = document(source)
        run = SimpleNamespace(**source.get_run(doc["run_id"]))
        artifact(source, run, name=ANALYSIS_ARTIFACT, content=json.dumps(doc).encode())
        artifact(source, run, name="large-evidence", content=b"evidence" * 1000)
        source.finalize_run(run.id, "completed", expected_revision=run.revision, key="finish")
        path = tmp_path / "run.zip"
        source.export_bundle(path)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        publication = target.publish_bundle(path, key="publish")
        assert publication["critical"] == "available"
        assert publication["archive"] == "verified"
        assert publication["history"] == "archived"
        assert target.publish_bundle(path, key="publish") == publication
        assert len(target.query_analysis(run.id)["items"]) == 5
        with target._transaction() as state:
            assert not state["run_commits"] and not state["events"]
        assert target.materialize_archive(run.id)["history"] == "materialized"
        with target._transaction() as state:
            assert len(state["run_commits"]) == 1 and len(state["events"]) == 1
        assert target.materialize_archive(run.id)["history"] == "materialized"
        assert target.publish_bundle(path, key="publish")["history"] == "materialized"


def test_changed_projection_cannot_replace_published_analysis(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as store:
        doc = document(store)
        store.publish_analysis(doc["run_id"], doc)
        doc["metrics"][0]["value"] = 100
        with pytest.raises(Conflict):
            store.publish_analysis(doc["run_id"], doc)


def test_failed_archive_upload_is_not_published_and_can_retry(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        doc = document(source)
        run = SimpleNamespace(**source.get_run(doc["run_id"]))
        artifact(source, run, name=ANALYSIS_ARTIFACT, content=json.dumps(doc).encode())
        path = tmp_path / "run.zip"
        source.export_bundle(path)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        original = target.put_artifact
        def fail(*args, **kwargs):
            raise OSError("Injected object service outage")
        monkeypatch.setattr(target, "put_artifact", fail)
        with pytest.raises(OSError):
            target.publish_bundle(path, key="publish")
        failed = target.analysis_publication(run.id)
        assert failed["critical"] == "pending" and failed["archive"] == "failed"
        monkeypatch.setattr(target, "put_artifact", original)
        assert target.publish_bundle(path, key="publish")["archive"] == "verified"


def test_invalid_projection_does_not_register_run(tmp_path):
    from pydantic import ValidationError

    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        doc = document(source)
        run = SimpleNamespace(**source.get_run(doc["run_id"]))
        doc["metrics"][0]["source_commit_seq"] = 100
        artifact(source, run, name=ANALYSIS_ARTIFACT, content=json.dumps(doc).encode())
        path = tmp_path / "run.zip"
        source.export_bundle(path)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        with pytest.raises(ValidationError):
            target.publish_bundle(path, key="invalid")
        with target._transaction() as state:
            assert not state["runs"]


def test_deletion_during_materialization_does_not_resurrect_run(tmp_path, monkeypatch):
    from quorum.storage import bundle
    from quorum.storage.errors import NotFound

    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        doc = document(source)
        run = SimpleNamespace(**source.get_run(doc["run_id"]))
        artifact(source, run, name=ANALYSIS_ARTIFACT, content=json.dumps(doc).encode())
        source.finalize_run(run.id, "completed", expected_revision=run.revision, key="finish")
        path = tmp_path / "run.zip"
        source.export_bundle(path)
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        target.publish_bundle(path, key="publish")
        original = bundle.read_bundle
        def delete_before_import(*args):
            result = original(*args)
            target.delete_run(run.id, key="delete")
            target.process_pending_operations()
            return result
        monkeypatch.setattr(bundle, "read_bundle", delete_before_import)
        with pytest.raises(NotFound):
            target.materialize_archive(run.id)
        with target._transaction() as state:
            assert run.id not in state["runs"]
            assert run.id not in state["analysis_publications"]
