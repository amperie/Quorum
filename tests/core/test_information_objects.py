import base64
import gzip

import pytest

from quorum.bootstrap import core_registry
from quorum.core.space_config import InformationSpaceConfig
from quorum.core.space_runtime import forward, publish
from quorum.core.spaces import (
    InformationObject,
    SpaceState,
    SpaceWrite,
    describe_spaces,
    space_directory_prompt,
)


def test_typed_space_policy_route_and_codec():
    topology = InformationSpaceConfig.model_validate({"spaces": [
        {"space_id": "source", "writers": ["sender"], "object_formats": ["vector"], "max_object_bytes": 4},
        {"space_id": "destination", "readers": ["receiver"], "object_formats": []}],
        "routes": [{"route_id": "route", "source": "source", "destination": "destination"}]}).topology()
    obj = InformationObject(format="vector", shape=(1,), data="AAAAAA==")
    write = SpaceWrite(space_id="source", kind="vector", payload=obj)
    state = SpaceState(topology=topology)
    for actor, proposal in (("receiver", write), ("sender", SpaceWrite(space_id="source", kind="text", payload=obj))):
        with pytest.raises(ValueError):
            publish(state, proposal, actor, "test", 0, 0)
    state, source, root = publish(state, write, "sender", "test", 0, 0)
    assert source.origin == "sender" and not forward(state, root, 0)[1]
    codec = core_registry().codec
    assert codec.loads(codec.dumps(state)) == state
    assert "vector" in space_directory_prompt(describe_spaces(topology, "sender"))


@pytest.mark.parametrize("args", [
    {"format": "matrix", "data": "AAAAAA==", "shape": (1,)},
    {"format": "vector", "data": "AA==", "shape": (1,)},
    {"format": "gzip", "data": base64.b64encode(gzip.compress(b'x')[:-1]).decode()},
    {"format": "json", "data": "NaN"},
])
def test_malformed_object(args):
    with pytest.raises(ValueError):
        InformationObject(**args)
