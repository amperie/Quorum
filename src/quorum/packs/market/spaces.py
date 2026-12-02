"""Validate feed provenance and consume only delivered, configured space projections."""
from quorum.core.config import RunConfig
from quorum.core.contracts import AgentView, Record
from quorum.core.spaces import SpaceItem, SpaceTopology
from quorum.packs.market.config import MarketConfig


def reachable(topology: SpaceTopology, source: str, kinds: frozenset[str]) -> set[str]:
    reached = {source}
    pending = [source]
    while pending:
        parent = pending.pop()
        for route in topology.routes:
            if route.source == parent and (not route.kinds or route.kinds & kinds) and route.destination not in reached:
                reached.add(route.destination)
                pending.append(route.destination)
    return reached


def validate_feeds(config: RunConfig, params: MarketConfig) -> frozenset[str]:
    feeds = params.information_space_feeds
    if feeds is None:
        return frozenset()
    if config.engine.information_spaces is None:
        raise ValueError("market space feeds require engine information_spaces")
    if params.data.public_latency_us or params.data.private_latency_us:
        raise ValueError("configure market feed delays on space routes, not legacy feed latency")
    actors = {a.actor_id for a in config.actors}
    if set(feeds.private_sources) != actors:
        raise ValueError("provide one private feed source for every actor")
    sources = [feeds.public_source, *feeds.private_sources.values()]
    if len(sources) != len(set(sources)):
        raise ValueError("market public/private feed sources must be distinct")
    topology = config.engine.information_spaces.topology()
    trusted = set()
    for source in sources:
        space = topology.space(source)
        if space.kind != "world" or not space.system_write:
            raise ValueError("market feed sources must be system-writable world spaces")
    for actor, source in [(None, feeds.public_source), *feeds.private_sources.items()]:
        kinds = frozenset({"market.market", "market.news"} if actor is None else {
            "market.account", "market.private_values", "market.signal", "market.news", "core.receipt"})
        reached = reachable(topology, source, kinds)
        for name in reached:
            space = topology.space(name)
            if space.writers or (name != source and space.system_write):
                raise ValueError("market feed projections cannot accept unrelated writes")
            if actor is not None and not space.readers <= {actor}:
                raise ValueError("private market feed would expose another agent's information")
        trusted.update(reached)
    # A separate source or an agent-writable forum must not inject trusted typed snapshots.
    if any(r.destination in trusted and r.source not in trusted for r in topology.routes):
        raise ValueError("untrusted route enters market feed spaces")
    return frozenset(trusted)


def payloads(view: AgentView, trusted: frozenset[str] | None = None) -> tuple[Record, ...]:
    items = view.public_data + view.private_data
    if trusted is None:
        return items
    return tuple(item.payload for item in items if isinstance(item, SpaceItem) and item.space_id in trusted)
