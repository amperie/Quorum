"""Pure space publication/routing; the engine commits and delivers the results."""
import hashlib
from collections.abc import Callable

from quorum.core.composition import compose
from quorum.core.indexes import IdentityCache
from quorum.core.spaces import (
    InformationObject,
    ModelStateReference,
    ObjectProvenance,
    ProjectedItem,
    SourceItem,
    SpaceItem,
    SpaceState,
    SpaceWrite,
    TypedSpace,
    project,
)


def _space_index(state: SpaceState) -> tuple[set[str], dict[str, ProjectedItem]]:
    return {s.source_id for s in state.sources}, {p.item.item_id: p for p in reversed(state.projections)}


_INDEX = IdentityCache(_space_index)


def projection_by_id(state: SpaceState, item_id: str) -> ProjectedItem | None:
    return _INDEX.get(state)[1].get(item_id)


StateVerifier = Callable[[str | None, ModelStateReference], bool]


def authentic(write: SpaceWrite, origin: str | None, verify: StateVerifier | None) -> bool:
    return not isinstance(write.payload, ModelStateReference) or (verify is not None and verify(origin, write.payload))


def payload_bytes(payload: InformationObject | ModelStateReference) -> int:
    return payload.size_bytes if isinstance(payload, ModelStateReference) else len(payload.bytes())


def write_permitted(state: SpaceState, write: SpaceWrite, origin: str | None, round_start: int) -> bool:
    space = state.topology.space(write.space_id)
    if not isinstance(space, TypedSpace):
        return True
    if not space.accepts(write.kind, write.payload) or (origin is not None and not space.permits(origin, write.kind, write=True)):
        return False
    if space.max_total_bytes_per_writer is None and space.max_writes_per_round is None:
        return True
    prior = [s for s in state.sources if s.space_id == write.space_id and s.origin == origin]
    if space.max_writes_per_round is not None and sum(s.created_at >= round_start for s in prior) >= space.max_writes_per_round:
        return False
    assert isinstance(write.payload, (InformationObject, ModelStateReference))
    total = sum(payload_bytes(s.payload) for s in prior if isinstance(s.payload, (InformationObject, ModelStateReference)))
    return space.max_total_bytes_per_writer is None or total + payload_bytes(write.payload) <= space.max_total_bytes_per_writer


def publish(state: SpaceState, write: SpaceWrite, origin: str | None, source_id: str,
            now: int, available_at: int, verify: StateVerifier | None = None, round_start: int = 0) -> tuple[SpaceState, SourceItem, ProjectedItem]:
    if type(available_at) is not int or available_at < now:
        raise ValueError("space availability precedes publication")
    if not state.topology.can_write(write.space_id, origin):
        raise ValueError("space write forbidden")
    if not write_permitted(state, write, origin, round_start):
        raise ValueError("space object forbidden")
    if not authentic(write, origin, verify):
        raise ValueError("untrusted model state")
    if source_id in _INDEX.get(state)[0]:
        raise ValueError("duplicate space source")
    source = SourceItem(source_id=source_id, space_id=write.space_id, origin=origin,
                        kind=write.kind, payload=write.payload, created_at=now)
    root = ProjectedItem(source_id=source_id, item=SpaceItem(
        item_id="space:" + hashlib.sha256(source_id.encode()).hexdigest(), space_id=write.space_id,
        kind=write.kind, payload=write.payload, visible_at=available_at))
    return compose(SpaceState, topology=state.topology, sources=state.sources + (source,),
                   projections=state.projections + (root,)), source, root


def provenance(source: SourceItem) -> ObjectProvenance | None:
    obj = source.payload
    if not isinstance(obj, (InformationObject, ModelStateReference)):
        return None
    raw = obj.bytes() if isinstance(obj, InformationObject) else None
    return ObjectProvenance(source_id=source.source_id, size_bytes=payload_bytes(obj),
        content_hash=hashlib.sha256(raw).hexdigest() if raw is not None else None,
        encoding="artifact" if raw is None else "utf8" if source.kind in {"text", "json", "sparse"} else "base64")


def forward(state: SpaceState, parent: ProjectedItem, now: int) -> tuple[SpaceState, tuple[ProjectedItem, ...]]:
    children = tuple(project(parent, route, now) for route in state.topology.routes
                     if route.source == parent.item.space_id and (not route.kinds or parent.item.kind in route.kinds))
    children = tuple(child for child in children
                     if not isinstance(dest := state.topology.space(child.item.space_id), TypedSpace)
                     or dest.accepts(child.item.kind, child.item.payload))
    return (compose(SpaceState, topology=state.topology, sources=state.sources,
                    projections=state.projections + children) if children else state), children
