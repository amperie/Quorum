import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import AccessDenied, IntegrityError
from quorum.storage.models import AccessContext, digest
from tests.test_analysis_storage import document


def test_content_dedup_scoping_and_lazy_reads(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        values = [{"messages": [{"role": "system", "content": "space descriptions"}]}, {"result": "exact"}]
        doc["contents"] = [dict(key=digest(["researcher-only", None, value]), value=value) for value in values]
        publication = store.publish_analysis(doc["run_id"], doc)
        assert store.publish_analysis(doc["run_id"], doc) == publication
        with store._transaction() as state:
            assert len(state["analysis_contents"]) == 2
            assert len({r["artifact_id"] for r in state["analysis_contents"].values()}) == 1
            assert all("value" not in r for r in state["analysis_contents"].values())
        original = store.read_artifact
        monkeypatch.setattr(store, "read_artifact", lambda *a: pytest.fail("Summary fetched detailed content"))
        assert len(store.query_analysis(doc["run_id"])["items"]) == 5
        monkeypatch.setattr(store, "read_artifact", original)
        assert store.read_analysis_content(doc["run_id"], doc["contents"][0]["key"]) == values[0]
        store.access = AccessContext(role="agent", subject_id="A")
        with pytest.raises(AccessDenied):
            store.read_analysis_content(doc["run_id"], doc["contents"][0]["key"])


def test_content_hash_is_verified(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        doc = document(store)
        doc["contents"] = [dict(key="a" * 64, value="changed")]
        with pytest.raises(IntegrityError):
            store.publish_analysis(doc["run_id"], doc)
        assert store.analysis_publication(doc["run_id"]) is None
