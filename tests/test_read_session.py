import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict
from tests.storage_contract import seed


def test_read_session_loads_once_and_rejects_writes(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        loads = []
        original = store._load
        def load():
            loads.append(True)
            return original()
        monkeypatch.setattr(store, "_load", load)
        with store.read_session():
            first = store.get_run(run.id)
            with store.read_session():
                assert store.get_run(run.id) == first
            with pytest.raises(Conflict, match="read session"):
                store.update_run_metadata(run.id, {"user": {"notes": "not committed"}},
                    expected_revision=first["revision"], key="forbidden")
        assert len(loads) == 1
        assert store.get_run(run.id) == first
        assert len(loads) == 2


def test_failed_session_does_not_leak_snapshot(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        with pytest.raises(RuntimeError):
            with store.read_session():
                raise RuntimeError("abort")
        first = store.get_run(run.id)
        store.update_run_metadata(run.id, {"user": {"notes": "visible"}},
            expected_revision=first["revision"], key="after")
        with store.read_session():
            assert store.get_run(run.id)["metadata_json"]["user"]["notes"] == "visible"


def test_read_session_does_not_leak_into_concurrent_writer(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    started = Event()
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        def write():
            started.set()
            current = store.get_run(run.id)
            return store.update_run_metadata(run.id, {"user": {"notes": "concurrent"}},
                expected_revision=current["revision"], key="concurrent")
        with ThreadPoolExecutor(max_workers=1) as executor:
            with store.read_session():
                pending = executor.submit(write)
                assert started.wait(2)
                assert store.get_run(run.id)["metadata_json"] == {}
            assert pending.result(timeout=5).state == "succeeded"
        assert store.get_run(run.id)["metadata_json"]["user"]["notes"] == "concurrent"
