import json

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import IntegrityError
from tests.storage_contract import seed


def test_automatic_compaction_and_other_instance_visibility(tmp_path):
    config = StorageConfig(file={"root": tmp_path / "store"})
    with create_backend(config) as writer, create_backend(config) as reader:
        _, _, run = seed(writer)
        reader.get_run(run.id)
        for index in range(70):
            current = writer.get_run(run.id)
            writer.update_run_metadata(run.id, {"user": {"notes": str(index)}},
                expected_revision=current["revision"], key=f"update-{index}")
        assert len(list((writer.root / "journal").glob("*.txn"))) <= 32
        assert reader.get_run(run.id)["metadata_json"] == {"user": {"notes": "69"}}
        reader.compact()
        assert writer.get_run(run.id) == reader.get_run(run.id)


def test_failed_nested_mutation_does_not_poison_cached_snapshot(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        store.compact()
        original = store.get_run(run.id)
        with pytest.raises(RuntimeError):
            with store._transaction(write=True) as state:
                state["runs"][run.id]["metadata_json"]["user"] = {"notes": "uncommitted"}
                raise RuntimeError("rollback")
        assert store.get_run(run.id) == original
        with store._transaction(write=True) as state:
            del state["runs"][run.id]
            state["runs"][run.id] = original
        assert store.get_run(run.id) == original


def test_cached_snapshot_still_detects_tampering(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        seed(store)
        store.compact()
        store.health()
        path = store.root / "snapshot.json"
        value = json.loads(path.read_bytes())
        value["body"]["state"]["meta"]["revision"] += 1
        path.write_text(json.dumps(value))
        with pytest.raises(IntegrityError, match="checksum"):
            store.health()


def test_warm_reads_reuse_verified_snapshot_without_row_copies(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        store.compact()
        store.health()
        import quorum.storage.file as file_store

        monkeypatch.setattr(file_store, "canonical", lambda *args: pytest.fail("snapshot reserialized"))
        monkeypatch.setattr(file_store, "deepcopy", lambda *args: pytest.fail("untouched row copied"))
        store.health()
        with store._transaction(write=True) as state:
            assert run.id in state["runs"].rows


def test_automatic_compaction_failure_precedes_new_commit(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        while len(list((store.root / "journal").glob("*.txn"))) < 32:
            current = store.get_run(run.id)
            store.update_run_metadata(run.id, {"user": {"notes": str(current["revision"])}},
                expected_revision=current["revision"], key=f"prepare-{current['revision']}")
        before = store.get_run(run.id)
        original = store._save_snapshot

        def fail(*args):
            raise OSError("snapshot unavailable")

        monkeypatch.setattr(store, "_save_snapshot", fail)
        with pytest.raises(OSError):
            store.update_run_metadata(run.id, {"user": {"notes": "new"}},
                expected_revision=before["revision"], key="retryable")
        assert store.get_run(run.id) == before
        monkeypatch.setattr(store, "_save_snapshot", original)
        store.update_run_metadata(run.id, {"user": {"notes": "new"}},
            expected_revision=before["revision"], key="retryable")
        assert store.get_run(run.id)["metadata_json"] == {"user": {"notes": "new"}}


def test_operation_lookup_only_copies_matching_row(monkeypatch):
    from quorum.storage.file import TransactionTable

    rows = {str(i): {"key": f"operation-{i}", "result": {"nested": i}} for i in range(1000)}
    table = TransactionTable(rows)
    assert table.find("key", "missing") is None
    assert not table.changed
    table.find("key", "operation-999")["result"]["nested"] = -1
    assert list(table.changed) == ["999"]
    assert rows["999"]["result"]["nested"] == 999


def test_event_position_does_not_copy_historical_payloads(tmp_path):
    from quorum.storage.file import TransactionTable

    with create_backend(StorageConfig(file={"root": tmp_path})) as store:
        events = TransactionTable({str(i): {"run_id": "a" if i < 999 else "b",
            "seq": i, "sim_time_us": i * 10, "phase": 3,
            "payload_json": {"large": [1] * 1000}} for i in range(1000)})
        assert store._event_position({"events": events}, "a") == (998, (9980, 3))
        assert not events.changed
        assert store._event_position({"events": events}, "missing") == (0, (0, 0))


def test_snapshot_publication_serializes_body_once_and_reuses_it(tmp_path, monkeypatch):
    import quorum.storage.file as file_store

    with create_backend(StorageConfig(file={"root": tmp_path})) as store:
        seed(store)
        original = file_store.canonical
        serialized = []
        def encode(value):
            serialized.append(value)
            return original(value)
        monkeypatch.setattr(file_store, "canonical", encode)
        store.compact()
        assert len(serialized) == 1
        store.health()
        assert len(serialized) == 1
        envelope = json.loads((store.root / "snapshot.json").read_bytes())
        assert original(envelope) == (store.root / "snapshot.json").read_bytes()


def test_warm_journal_is_reused_but_changed_bytes_are_verified(tmp_path, monkeypatch):
    import quorum.storage.file as file_store

    config = StorageConfig(file={"root": tmp_path / "store"})
    with create_backend(config) as store, create_backend(config) as other:
        _, _, run = seed(store)
        store.get_run(run.id)
        loads = file_store.json.loads
        calls = []
        monkeypatch.setattr(file_store.json, "loads", lambda raw: (calls.append(len(raw)), loads(raw))[1])
        store.get_run(run.id)
        assert calls == []
        other.update_run_metadata(run.id, {"user": {"notes": "other writer"}},
                                  expected_revision=store.get_run(run.id)["revision"], key="other")
        assert store.get_run(run.id)["metadata_json"]["user"]["notes"] == "other writer"
        assert calls
        path = max((store.root / "journal").glob("*.txn"))
        raw = path.read_bytes()
        path.write_bytes(raw[:-2] + (b"0" if raw[-2:-1] != b"0" else b"1") + raw[-1:])
        with pytest.raises(IntegrityError, match="checksum"):
            store.get_run(run.id)


def test_large_journal_compacts_before_next_write(tmp_path, monkeypatch):
    import quorum.storage.file as file_store

    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        store.compact()
        before = (store.root / "snapshot.json").read_bytes()
        store.update_run_metadata(run.id, {"user": {"notes": "x" * 4096}},
                                  expected_revision=store.get_run(run.id)["revision"], key="large")
        monkeypatch.setattr(file_store, "JOURNAL_COMPACT_BYTES", 2048)
        with store._transaction(write=True):
            pass
        assert (store.root / "snapshot.json").read_bytes() != before
        assert not list((store.root / "journal").glob("*.txn"))
        assert store.get_run(run.id)["metadata_json"]["user"]["notes"] == "x" * 4096


def test_journal_cache_is_not_mutated_by_failed_write(tmp_path):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        _, _, run = seed(store)
        original = store.get_run(run.id)
        with pytest.raises(RuntimeError):
            with store._transaction(write=True) as state:
                state["runs"][run.id]["metadata_json"]["bad"] = "uncommitted"
                raise RuntimeError("rollback")
        assert store.get_run(run.id) == original
