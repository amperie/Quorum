import pytest
from test_space_engine import make_engine

from quorum.core.engine import SpaceEngineSnapshot
from quorum.core.replay import ReplayVerifier
from quorum.services.engine_recording import BackendRecorder
from quorum.storage import StorageConfig, create_backend
from tests.storage_contract import seed


@pytest.fixture(params=["file", "remote"])
def space_storage(request, tmp_path):
    if request.param == "remote":
        yield request.getfixturevalue("remote_backend")
    else:
        with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
            yield storage


def test_populated_spaces_survive_raw_ingestion_and_exact_commit_replay(space_storage):
    storage = space_storage
    _, _, run = seed(storage)
    engine = make_engine()
    codec = engine.registry.codec
    initial = engine.snapshot()
    with storage.recording_session(run.id) as writer:
        recorder = BackendRecorder(writer, run.id, engine)
        result = engine.run()
        assert result.status == "completed"
        snapshot = engine.snapshot()
        assert isinstance(snapshot, SpaceEngineSnapshot)
        assert len(snapshot.spaces.sources) == 1 and len(snapshot.spaces.projections) == 4
        artifact_id = recorder.artifact("space-final.json", codec.dumps(snapshot).encode())

    assert not storage.has_pending_recording(run.id)
    stored = storage.read_commits(run.id)
    assert codec.decode(stored[0]["record_json"]["engine_initial"]) == initial
    decoded = [codec.decode(row["record_json"]["engine_commit"]) for row in stored[1:]]
    assert decoded == engine.commits
    assert codec.loads(storage.read_artifact(artifact_id).decode()) == snapshot
    assert {event["access_class"] for row in stored for event in row["events"]} == {"researcher-only"}

    replay = make_engine()
    verifier = ReplayVerifier(decoded)
    replay.sink = verifier
    assert replay.run() == result
    assert verifier.index == len(decoded)
    assert replay.snapshot() == snapshot
