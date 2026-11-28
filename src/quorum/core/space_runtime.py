"""Pure space publication/routing; the engine commits and delivers the results."""
import hashlib
from dataclasses import replace

from quorum.core.spaces import ProjectedItem, SourceItem, SpaceItem, SpaceState, SpaceWrite, project


def publish(state: SpaceState, write: SpaceWrite, origin: str | None, source_id: str,
            now: int, available_at: int) -> tuple[SpaceState, SourceItem, ProjectedItem]:
    if type(available_at) is not int or available_at < now:
        raise ValueError("space availability precedes publication")
    if not state.topology.can_write(write.space_id, origin):
        raise ValueError("space write forbidden")
    if any(s.source_id == source_id for s in state.sources):
        raise ValueError("duplicate space source")
    source = SourceItem(source_id=source_id, space_id=write.space_id, origin=origin,
                        kind=write.kind, payload=write.payload, created_at=now)
    root = ProjectedItem(source_id=source_id, item=SpaceItem(
        item_id="space:" + hashlib.sha256(source_id.encode()).hexdigest(), space_id=write.space_id,
        kind=write.kind, payload=write.payload, visible_at=available_at))
    return replace(state, sources=state.sources + (source,), projections=state.projections + (root,)), source, root


def forward(state: SpaceState, parent: ProjectedItem, now: int) -> tuple[SpaceState, tuple[ProjectedItem, ...]]:
    children = tuple(project(parent, route, now) for route in state.topology.routes
                     if route.source == parent.item.space_id and (not route.kinds or parent.item.kind in route.kinds))
    return replace(state, projections=state.projections + children), children
