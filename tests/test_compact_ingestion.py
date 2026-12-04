import json
from io import BytesIO

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict, IntegrityError, NotFound
from quorum.storage.models import (
    CommitBatch,
    Event,
    EventQuery,
    canonical,
    canonical_commit_hash,
    digest,
    uid,
)
from quorum.storage.raw import RawRunWriter, records
from quorum.storage.references import LITERAL, REF
from tests.storage_contract import seed


@pytest.fixture(params=["file", "remote"])
def store(request, tmp_path):
    if request.param == "remote":
        yield request.getfixturevalue("remote_backend")
    else:
        with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as backend:
            yield backend


def recording(store):
    _, _, run = seed(store)
    path = store._raw_path(run.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = RawRunWriter(path.open("xb"), store.get_run(run.id), 10000000)
    shared = {"type": "shared", "version": 1, "fields": {"text": "雪" * 500}}
    payload = {"copies": [shared] * 3, "literal": {REF: "not-a-reference"},
               "nested": {LITERAL: {REF: "still-literal"}}}
    batches = []
    for seq in range(1, 4):
        current = writer.get_run(run.id)
        batch = CommitBatch(run_id=run.id, seq=seq, expected_revision=current["revision"],
            previous_hash=current["last_commit_hash"], state_hash=f"state-{seq}", sim_time_us=seq,
            record_json=payload, events=[Event(type="tick", sim_time_us=seq, payload_json=payload,
                source_event_ids=[batches[-1].events[0].id] if batches else [])])
        writer.commit_transition(batch, key=f"commit-{seq}")
        batches.append(batch)
    writer.close()
    return run, path, batches


def write_frames(path, bodies):
    previous, lines = None, []
    for body in bodies:
        body["previous"] = previous
        previous = digest(body)
        lines.append(canonical({"body": body, "hash": previous}) + b"\n")
    path.write_bytes(b"".join(lines))


@pytest.mark.parametrize("legacy", [False, True, "mixed"])
def test_ingested_payloads_hashes_events_and_normal_retries_match(store, legacy, monkeypatch):
    run, path, batches = recording(store)
    if legacy:
        content = path.read_bytes()
        bodies = [{"record": frame} for frame in records(BytesIO(content))]
        if legacy == "mixed":
            original = [json.loads(line)["body"] for line in content.splitlines()]
            bodies[1] = original[1]  # Defines nodes reused by the final compact commit.
            bodies[3] = original[3]
        write_frames(path, bodies)
    with monkeypatch.context() as patch:
        if not legacy:
            from quorum.storage import common
            from quorum.storage.ingest_graph import IngestGraph
            pack, decode = common.pack_row, IngestGraph.decode
            def no_repack(state, table, row):
                assert table not in {"run_commits", "events"}, "compact commit repacked"
                return pack(state, table, row)
            def no_expansion(self, value, **kwargs):
                assert not isinstance(value, dict) or value.get("method") != "commit_transition"
                return decode(self, value, **kwargs)
            patch.setattr(common, "pack_row", no_repack)
            patch.setattr(IngestGraph, "decode", no_expansion)
        assert store.ingest_recording(run.id)["operations"] == 3
    commits = store.read_commits(run.id)
    events = store.read_events(EventQuery(run_id=run.id)).items
    for batch, stored, event in zip(batches, commits, events, strict=True):
        expected = batch.model_dump(mode="json")
        assert {key: stored[key] for key in expected} == expected
        assert stored["record_hash"] == canonical_commit_hash(expected)
        assert {key: event[key] for key in Event.model_fields} == expected["events"][0]
        receipt = store.commit_transition(batch, key=f"commit-{batch.seq}")
        assert receipt.result["record_hash"] == stored["record_hash"]
    # Public results must still be independent, including shared graph occurrences.
    commits[0]["record_json"]["copies"][0]["fields"]["text"] = "changed"
    assert commits[0]["record_json"]["copies"][1] != commits[0]["record_json"]["copies"][0]
    assert store.read_commits(run.id)[0]["record_json"] == batches[0].record_json
    with pytest.raises(Conflict, match="different content"):
        store.commit_transition(batches[0].model_copy(update={"record_json": {"changed": True}}), key="commit-1")


@pytest.mark.parametrize("fault", ["checksum", "missing", "redefinition", "source", "foreign", "duplicate"])
def test_invalid_compact_recording_is_atomic_and_retained(store, fault):
    run, path, _ = recording(store)
    bodies = [json.loads(line)["body"] for line in path.read_bytes().splitlines()]
    first, second = bodies[1]["record"], bodies[2]["record"]
    if fault == "checksum":
        next(iter(first["records"].values()))["payload"]["fields"]["text"] = "corrupted"
    elif fault == "missing":
        first["records"] = {}
    elif fault == "redefinition":
        second["records"] = first["records"]
        second["records"] = json.loads(json.dumps(second["records"]))
        next(iter(second["records"].values()))["payload"]["version"] = 2
    elif fault == "source":
        second["value"]["batch"]["events"][0]["source_event_ids"] = [uid()]
    elif fault == "foreign":
        second["value"]["batch"]["run_id"] = "foreign"
    else:
        second["value"]["batch"]["events"][0]["id"] = first["value"]["batch"]["events"][0]["id"]
    write_frames(path, bodies)
    with pytest.raises((IntegrityError, Conflict, NotFound)):
        store.ingest_recording(run.id)
    assert path.exists()
    assert store.read_commits(run.id) == []
    assert store.read_events(EventQuery(run_id=run.id)).items == []
    assert store.get_run(run.id)["last_commit_seq"] == 0


@pytest.mark.parametrize("identity", ["canonical-v1", "merkle-v1"])
def test_remote_compact_ingestion_exact_replay(remote_backend, identity, monkeypatch):
    from pathlib import Path

    from quorum.core.config import load_config
    from quorum.core.models import ModelGateway
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.engine_runs import EngineRuns

    config = load_config(Path("configs/toy.yaml"))
    config = config.model_copy(update={"engine": config.engine.model_copy(update={"state_identity": identity})})
    result = EngineRuns(remote_backend).execute(config)
    assert result["status"] == "completed"
    monkeypatch.setattr(ModelGateway, "_call", lambda *args: pytest.fail("provider called during replay"))
    replay = EngineReplay(remote_backend).replay(result["run_id"])
    assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
