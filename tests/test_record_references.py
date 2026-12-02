from copy import deepcopy
from hashlib import sha256
from io import BytesIO

import pytest

from quorum.storage import StorageConfig, create_backend
from quorum.storage.blob_codec import decode, prepare
from quorum.storage.errors import IntegrityError
from quorum.storage.models import CommitBatch, Event, EventQuery, Run, canonical, digest
from quorum.storage.raw import records
from quorum.storage.references import LITERAL, REF, RecordPool
from tests.storage_contract import artifact, seed


def record(text="x" * 1000):
    return {"type": "example.record", "version": 1, "fields": {"text": text}}


def test_references_are_shared_lossless_and_detached():
    pool = RecordPool()
    value = [record(), record(), {REF: "literal"}, {LITERAL: {REF: "nested"}}]
    packed = pool.encode(value)
    assert len(pool.nodes) == 1 and packed[0] == packed[1]
    assert pool.decode(packed) == value
    assert pool.decode(packed, max_bytes=len(canonical(value))) == value
    with pytest.raises(IntegrityError):
        pool.decode(packed, max_bytes=len(canonical(value)) - 1)
    restored = pool.decode(packed)
    restored[0]["fields"]["text"] = "changed"
    assert restored[1] == value[1]
    assert pool.decode(packed) == value
    broken = deepcopy(pool.nodes)
    next(iter(broken.values()))["payload"]["fields"]["text"] = "corrupted"
    with pytest.raises(IntegrityError):
        RecordPool(broken).decode(packed)
    with pytest.raises(IntegrityError):
        RecordPool().decode(packed)


def test_internal_shared_decode_does_not_change_raw_nodes():
    pool = RecordPool()
    packed = pool.encode([record(), record()])
    shared = pool.decode(packed, shared=True)
    assert shared[0] is shared[1]
    assert shared == RecordPool(pool.nodes).decode(packed)
    shared[0]['fields']['text'] = 'changed ephemeral summary'
    assert RecordPool(pool.nodes).decode(packed) == [record(), record()]


@pytest.mark.parametrize("value", [{REF: []}, {REF: "wrong"}, {LITERAL: []}, {LITERAL: {"wrong": 1}}])
def test_malformed_references_fail_closed(value):
    with pytest.raises(IntegrityError):
        RecordPool().decode(value)


def test_legacy_raw_frames_remain_readable():
    expected = [{"type": "header", "format": 1}, {"type": "operation", "value": record()}, {"type": "seal"}]
    previous, lines = None, []
    for value in expected:
        body = {"previous": previous, "record": value}
        previous = digest(body)
        lines.append(canonical({"body": body, "hash": previous}) + b"\n")
    assert list(records(BytesIO(b"".join(lines)))) == expected


@pytest.mark.parametrize("content", [b"small", b"\x00\xff" * 40000,
    b'{ "noncanonical": "' + b"x" * 70000 + b'" }', canonical([record("雪" * 1000)] * 100)])
def test_blob_compression_exact_and_bounded(content):
    metadata, physical = prepare(content)
    blob = {**metadata, "size_bytes": len(content), "sha256": sha256(content).hexdigest()}
    assert decode(blob, physical) == content
    assert decode({"size_bytes": len(content), "sha256": blob["sha256"]}, content) == content
    if len(content) >= 65536:
        assert metadata["encoding"].startswith("gzip") and len(physical) < len(content) / 10
        with pytest.raises(IntegrityError):
            decode({**blob, "size_bytes": 10}, physical)
        with pytest.raises(IntegrityError):
            decode({**blob, "stored_size_bytes": len(physical) + 1}, physical + b"x")
        damaged = bytearray(physical)
        damaged[-5] ^= 1
        with pytest.raises(IntegrityError):
            decode(blob, bytes(damaged))
    with pytest.raises(IntegrityError):
        decode({**blob, "sha256": "0" * 64}, physical)


@pytest.fixture(params=["file", "remote"])
def store(request, tmp_path):
    if request.param == "remote":
        yield request.getfixturevalue("remote_backend")
    else:
        with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as backend:
            yield backend


def test_shared_records_compressed_artifacts_bundle_and_collection(store, tmp_path):
    experiment, episode, first = seed(store)
    second = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_run(second, key="second")
    payload = record()
    for run in (first, second):
        batch = CommitBatch(run_id=run.id, seq=1, expected_revision=1, sim_time_us=1,
            state_hash="state", record_json={"shared": payload},
            events=[Event(sim_time_us=1, type="tick", access_class="public", payload_json=payload)])
        store.commit_transition(batch, key=run.id)
        assert store.read_commits(run.id)[0]["record_json"] == batch.record_json
        assert store.read_events(EventQuery(run_id=run.id)).items[0]["payload_json"] == payload
    content = canonical([payload] * 200)
    spec = artifact(store, second, content=content)
    with store._transaction() as state:
        assert len(state["record_payloads"]) == 1
        assert all(isinstance(row["events"][0], str) for row in state["run_commits"].values())
        blob = deepcopy(state["blobs"][state["artifacts"][spec.id]["blob_id"]])
    assert blob["encoding"] == "gzip-records-v1"
    assert blob["stored_size_bytes"] < len(content) / 100
    if store.config.backend == "postgres_minio":
        head = store._client.head_object(Bucket=store.config.postgres_minio.minio.bucket, Key=store._key(blob))
        assert head["ContentLength"] == blob["stored_size_bytes"]
        assert head["Metadata"]["quorum-encoding"] == blob["encoding"]
    assert store.read_artifact(spec.id) == content
    bundle = tmp_path / "references.zip"
    store.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "restored"})) as restored:
        restored.import_bundle(bundle, key="restore")
        assert restored.read_commits(second.id) == store.read_commits(second.id)
        assert restored.read_artifact(spec.id) == content
    store.delete_run(first.id, key="delete-first")
    with store._transaction() as state:
        assert len(state["record_payloads"]) == 1
    store.delete_run(second.id, key="delete-second")
    with store._transaction() as state:
        assert len(state["record_payloads"]) == 0
