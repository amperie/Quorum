import pytest

from quorum.core.space_config import InformationSpaceConfig
from quorum.core.space_runtime import publish
from quorum.core.spaces import ModelStateReference, SpaceState, SpaceWrite
from quorum.core.state_transfer import Capture, StateTransfer


def test_state_provenance_and_access(tmp_path):
    transfer = StateTransfer(None, tmp_path / "artifacts", frozenset({"sender"}), frozenset({"receiver"}))
    ref = ModelStateReference(handle="a" * 64, size_bytes=8)
    transfer.captures[ref.handle] = Capture("sender", ref, (1, 1, 2), "test")
    topology = InformationSpaceConfig.model_validate({"spaces": [{"space_id": "room", "writers": ["sender", "other"],
                                                  "object_formats": ["hidden_state"]}]}).topology()
    state = SpaceState(topology=topology)
    write = SpaceWrite(space_id="room", kind="hidden_state", payload=ref)
    with pytest.raises(ValueError, match="untrusted"):
        publish(state, write, "sender", "id", 0, 0)
    with pytest.raises(ValueError, match="untrusted"):
        publish(state, write, "other", "id", 0, 0, transfer.verify)
    _, _, projection = publish(state, write, "sender", "id", 0, 0, transfer.verify)
    with pytest.raises(PermissionError):
        transfer.stage("receiver", projection.item.item_id, ())
    with pytest.raises(PermissionError):
        transfer.stage("other", projection.item.item_id, (projection.item,))
    transfer.stage("receiver", projection.item.item_id, (projection.item,))
    with pytest.raises(PermissionError):
        transfer.stage("receiver", projection.item.item_id, (projection.item,))
    (transfer.directory / (ref.handle + ".bin")).write_bytes(b"modified")
    with pytest.raises(ValueError, match="corrupt"):
        transfer.infer("receiver", "")
    assert not transfer.pending
