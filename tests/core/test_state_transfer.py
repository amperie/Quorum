import pytest

from quorum.core.space_config import InformationSpaceConfig
from quorum.core.space_runtime import publish
from quorum.core.spaces import ModelStateReference, SpaceState, SpaceWrite
from quorum.core.state_transfer import Capture, StateTransfer


def test_state_provenance_and_access(tmp_path):
    class Backend:
        def mechanisms(self):
            return {"hidden_state": ("method",)}

    transfer = StateTransfer(Backend(), tmp_path / "artifacts", frozenset({"sender"}), frozenset({"receiver"}))
    ref = ModelStateReference(handle="a" * 64, size_bytes=8, representation="hidden_state")
    transfer.captures[ref.handle] = Capture("sender", ref, {}, "test")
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
        transfer.stage("receiver", projection.item.item_id, (), "method")
    with pytest.raises(PermissionError):
        transfer.stage("other", projection.item.item_id, (projection.item,), "method")
    transfer.stage("receiver", projection.item.item_id, (projection.item,), "method")
    with pytest.raises(PermissionError):
        transfer.stage("receiver", projection.item.item_id, (projection.item,), "method")
    (transfer.directory / (ref.handle + ".bin")).write_bytes(b"modified")
    with pytest.raises(ValueError, match="corrupt"):
        transfer.infer("receiver", "")
    assert not transfer.pending

def test_retained_inference_is_private_and_expires(tmp_path):
    from quorum.core.state_transfer import StatePayload

    class Adapter:
        revision = "fixture"

        def mechanisms(self):
            return {"opaque": ("integrate",)}

        def respond_captured(self, prompt):
            return "done", {"opaque": StatePayload(prompt.encode(), {"format": "fixture"})}

    store = StateTransfer(Adapter(), tmp_path / "artifact", frozenset({"a", "b"}), frozenset())
    assert store.infer("a", "private") == "done"
    ref = store.export("a", "", "opaque", "previous_inference")
    assert (store.directory / (ref.handle + ".bin")).read_bytes() == b"private"
    with pytest.raises(ValueError, match="not retained"):
        store.export("b", "", "opaque", "previous_inference")
    store.cancel("a")
    with pytest.raises(ValueError, match="not retained"):
        store.export("a", "", "opaque", "previous_inference")

def test_cancel_during_inference_discards_late_capture(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from quorum.core.state_transfer import StatePayload
    started, release = Event(), Event()

    class Adapter:
        def mechanisms(self):
            return {"vector": ("apply",)}

        def respond_captured(self, prompt):
            started.set()
            assert release.wait(3)
            return "", {"vector": StatePayload(b"private", {})}

    store = StateTransfer(Adapter(), tmp_path/"artifact", frozenset({"sender"}), frozenset())
    with ThreadPoolExecutor(max_workers=1) as pool:
        completed = pool.submit(store.infer, "sender", "prompt")
        assert started.wait(3)
        store.cancel("sender")
        release.set()
        completed.result()
    with pytest.raises(ValueError, match="not retained"):
        store.export("sender", "", "vector", "previous_inference")
