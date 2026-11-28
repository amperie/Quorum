from dataclasses import FrozenInstanceError, dataclass, replace

import pytest

from quorum.core.codec import Codec
from quorum.core.contracts import Record
from quorum.core.spaces import (
    ProjectedItem,
    RedactedPayload,
    Route,
    Space,
    SpaceItem,
    SpaceTopology,
    Transform,
    VisibleField,
    project,
)


@dataclass(frozen=True, kw_only=True)
class Trade(Record):
    price: int = 100
    owner: str = "secret-owner"


def parent():
    return ProjectedItem(source_id="source", item=SpaceItem(item_id="root", space_id="world",
        kind="trade", payload=Trade(), visible_at=0))


def test_static_access_and_canonical_topology():
    world = Space(space_id="world", kind="world", system_write=True)
    feed = Space(space_id="feed", readers=frozenset({"A", "monitor"}), writers=frozenset({"A"}))
    topology = SpaceTopology(spaces=(world, feed), routes=(Route(route_id="r", source="world", destination="feed"),))
    assert topology == replace(topology, spaces=(feed, world))
    topology.validate_principals(frozenset({"A", "B"}), frozenset({"monitor"}))
    assert topology.can_write("world", None)
    assert not topology.can_write("world", "A")
    assert topology.can_write("feed", "A")
    assert not topology.can_write("feed", "B")
    assert not topology.can_write("feed", None)
    for actors, observers in [(frozenset({"A"}), frozenset()), (frozenset({"A"}), frozenset({"A", "monitor"}))]:
        with pytest.raises(ValueError):
            topology.validate_principals(actors, observers)
    with pytest.raises(ValueError, match="unknown"):
        topology.can_write("absent", "A")
    with pytest.raises(FrozenInstanceError):
        feed.space_id = "elsewhere"


@pytest.mark.parametrize("kwargs", [
    {"space_id": ""}, {"space_id": " trailing "},
    {"space_id": "x", "kind": "world", "readers": frozenset({"A"})},
    {"space_id": "x", "kind": "world", "writers": frozenset({"A"})},
    {"space_id": "x", "kind": "private"},
    {"space_id": "x", "kind": "private", "readers": frozenset({"A", "B"})},
    {"space_id": "x", "readers": frozenset({""})},
])
def test_invalid_space(kwargs):
    with pytest.raises(ValueError):
        Space(**kwargs)


@pytest.mark.parametrize("routes", [
    (Route(route_id="r", source="a", destination="missing"),),
    (Route(route_id="r", source="a", destination="a"),),
    (Route(route_id="r", source="a", destination="b"), Route(route_id="s", source="b", destination="a")),
    (Route(route_id="r", source="a", destination="b"), Route(route_id="r", source="a", destination="b")),
])
def test_invalid_graph(routes):
    with pytest.raises(ValueError):
        SpaceTopology(spaces=(Space(space_id="a"), Space(space_id="b")), routes=routes)
    with pytest.raises(ValueError, match="duplicate"):
        SpaceTopology(spaces=(Space(space_id="a"), Space(space_id="a")))


def test_redaction_delay_identity_and_lineage():
    original = parent()
    route = Route(route_id="tape", source="world", destination="public", version=2,
        transforms=(Transform(kind="identity"), Transform(kind="redact", fields=("owner",)),
                    Transform(kind="delay", delay_us=7), Transform(kind="delay", delay_us=3)))
    child = project(original, route, 5)
    assert child.item.visible_at == 15
    assert child.item.payload == RedactedPayload(fields=(VisibleField(name="price", value=100),))
    assert "secret-owner" not in repr(child)
    assert original.item.payload == Trade()
    assert (child.source_id, child.parent_id, child.route_version) == ("source", "root", 2)
    assert project(original, route, 5) == child
    assert project(original, replace(route, version=3), 5).item.item_id != child.item.item_id
    final = project(child, Route(route_id="digest", source="public", destination="summary",
        transforms=(Transform(kind="redact", fields=("price",)),)), 15)
    assert final.item.payload == RedactedPayload(fields=())
    assert final.parent_id == child.item.item_id
    assert project(original, replace(route, transforms=()), 5).item.payload == Trade()


@pytest.mark.parametrize("kwargs", [
    {"kind": "delay", "delay_us": -1}, {"kind": "delay", "delay_us": True},
    {"kind": "identity", "delay_us": 1}, {"kind": "redact"},
    {"kind": "identity", "fields": ("owner",)},
    {"kind": "redact", "fields": ("owner", "owner")},
    {"kind": "redact", "fields": ("",)},
])
def test_invalid_transform(kwargs):
    with pytest.raises(ValueError):
        Transform(**kwargs)


def test_fail_closed_redaction_and_match():
    route = Route(route_id="r", source="world", destination="tape")
    for bad in [replace(route, source="wrong"), replace(route, kinds=frozenset({"other"})),
                replace(route, transforms=(Transform(kind="redact", fields=("typo",)),))]:
        with pytest.raises(ValueError):
            project(parent(), bad, 0)
    with pytest.raises(TypeError, match="mutable"):
        VisibleField(name="unsafe", value={"hidden": []})


def test_space_records_roundtrip():
    from quorum.core import spaces
    codec = Codec()
    for cls in vars(spaces).values():
        if isinstance(cls, type) and issubclass(cls, Record) and cls.__module__ == spaces.__name__:
            codec.register(cls)
    codec.register(Trade)
    topology = SpaceTopology(spaces=(Space(space_id="world", kind="world"), Space(space_id="feed")),
        routes=(Route(route_id="r", source="world", destination="feed",
                      transforms=(Transform(kind="redact", fields=("owner",)),)),))
    for value in (topology, project(parent(), topology.routes[0], 0)):
        assert codec.loads(codec.dumps(value)) == value


def test_projection_cannot_go_back_in_time_or_have_partial_lineage():
    route = Route(route_id="r", source="world", destination="tape")
    for now in (-1, True, 0.5):
        with pytest.raises(ValueError):
            project(parent(), route, now)
    with pytest.raises(ValueError, match="lineage"):
        replace(parent(), parent_id="unexplained")
    with pytest.raises(ValueError, match="negative"):
        replace(parent().item, visible_at=-1)


def test_diamond_routes_keep_distinct_provenance_and_cannot_restore_redacted_fields():
    left = project(parent(), Route(route_id="left", source="world", destination="left",
        transforms=(Transform(kind="redact", fields=("owner",)),)), 0)
    right = project(parent(), Route(route_id="right", source="world", destination="right"), 0)
    a = project(left, Route(route_id="a", source="left", destination="joined"), 0)
    b = project(right, Route(route_id="b", source="right", destination="joined"), 0)
    assert a.source_id == b.source_id
    assert a.item.item_id != b.item.item_id
    assert "secret-owner" not in repr(a.item)
    assert b.item.payload == Trade()


def test_large_acyclic_graph_does_not_depend_on_python_recursion_limit():
    topology = SpaceTopology(spaces=tuple(Space(space_id=str(i)) for i in range(1100)),
        routes=tuple(Route(route_id=str(i), source=str(i), destination=str(i+1)) for i in range(1099)))
    assert len(topology.spaces) == 1100
