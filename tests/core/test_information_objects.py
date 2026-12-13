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

def test_per_member_formats_and_writer_budgets():
    from quorum.core.space_runtime import provenance, write_permitted
    topology = InformationSpaceConfig.model_validate({"spaces": [{"space_id": "shared", "writers": ["a", "b"],
        "readers": ["r"], "object_formats": ["text", "binary"], "max_total_bytes_per_writer": 3,
        "max_writes_per_round": 1, "member_formats": {"r": {"read": ["binary"]}, "b": {"write": []}}}]}).topology()
    write = SpaceWrite(space_id="shared", kind="text", payload=InformationObject(format="text", data="ab"))
    state = SpaceState(topology=topology)
    assert not write_permitted(state, write, "b", 0)
    state, source, _ = publish(state, write, "a", "id", 0, 0)
    assert provenance(source).size_bytes == 2 and len(provenance(source).content_hash) == 64
    short = SpaceWrite(space_id="shared", kind="text", payload=InformationObject(format="text", data="a"))
    assert not write_permitted(state, short, "a", 0)
    assert write_permitted(state, short, "a", 1)
    assert not write_permitted(state, write, "a", 1)
    assert describe_spaces(topology, "r")[0].formats == {"binary"}

def test_runtime_origin_is_independent_of_format_and_writer_grant():
    from quorum.core.contracts import AgentView
    from quorum.core.spaces import ModelStateReference
    from quorum.core.tools import object_tools
    for trusted in (False, True):
        topo = InformationSpaceConfig.model_validate({"spaces": [{"space_id":"room","writers":["a"],"readers":["a"],
            "object_formats":["vector", "text"], "trusted_runtime_only":trusted,
            "member_formats":{"a":{"read":["text"],"write":["vector"]}}}]}).topology()
        room = topo.space("room")
        symbolic = InformationObject(format="vector", data="AAAAAA==", shape=(1,))
        ref = ModelStateReference(handle="0"*64, size_bytes=4, representation="vector")
        assert room.accepts("vector", symbolic) == (not trusted) and room.accepts("vector", ref)
        directory = describe_spaces(topo, "a")
        assert directory[0].read_formats == {"text"} and directory[0].write_formats == {"vector"}
        available = {t.name for t in object_tools(AgentView(actor_id="a", as_of_time_us=0, private_data=directory))}
        assert ("publish_object" in available) == (not trusted)


def test_private_channel_prompt_explains_direction_and_scope():
    topology = InformationSpaceConfig.model_validate({"spaces": [
        {"space_id": "mail", "kind": "private", "readers": ["B"], "writers": ["A"]}]}).topology()
    sender = space_directory_prompt(describe_spaces(topology, "A"))
    assert 'write in the private channel "mail"' in sender
    assert 'send information to B' in sender and 'Only B can read directly' in sender
    receiver = space_directory_prompt(describe_spaces(topology, "B"))
    assert 'read in the private channel "mail"' in receiver and 'Messages can come from A' in receiver
    assert not space_directory_prompt(describe_spaces(topology, "C"))
