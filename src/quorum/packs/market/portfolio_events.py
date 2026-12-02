"""Realize seeded config events once, separately scheduling effects and disclosure."""
from dataclasses import replace

from quorum.core.config import RunConfig
from quorum.core.contracts import DomainEvent, Phase, ScheduledRequest
from quorum.core.randomness import stream
from quorum.packs.market.config import MarketConfig
from quorum.packs.market.portfolio import baseline, current_period
from quorum.packs.market.portfolio_config import PortfolioEventConfig
from quorum.packs.market.spaces import reachable
from quorum.packs.market.types import (
    PortfolioChange,
    PortfolioEvent,
    PortfolioNews,
    PortfolioNewsWrite,
    PortfolioState,
)


def occurrences(event: PortfolioEventConfig, rounds: int) -> range:
    if event.at_round is not None:
        return range(event.at_round, event.at_round + 1)
    return range(event.starting_round, min(rounds, (event.ending_round + 1) if event.ending_round is not None else rounds), event.every_rounds or 1)


def validate(config: RunConfig, params: MarketConfig) -> None:
    assert params.portfolio and params.information_space_feeds and config.engine.information_spaces
    actors = {a.actor_id for a in config.actors}
    if actors != {a.account_id for a in params.accounts}:
        raise ValueError("portfolio markets require every account to have an agent")
    topology = config.engine.information_spaces.topology()
    rounds = (config.engine.end_time_us-config.engine.start_time_us + config.engine.decision_interval_us-1)//config.engine.decision_interval_us
    slopes = {(v.account_id, v.symbol): v.slope_minor for v in params.portfolio.values}
    seen = set()
    for event in params.portfolio.events:
        if (event.at_round if event.at_round is not None else event.starting_round) >= rounds:
            raise ValueError("portfolio event starts outside the run")
        for publication in event.publications:
            if not set(publication.agents) <= actors:
                raise ValueError("unknown news recipient")
            if publication.audience == "space":
                source = topology.space(publication.space_id or "")
                if not source.system_write or source.writers or source.kind != "world":
                    raise ValueError("news source must be a system-only world space")
                for name in reachable(topology, source.space_id, frozenset({"market.news"})):
                    destination = topology.space(name)
                    if destination.writers or (name != source.space_id and destination.system_write):
                        raise ValueError("news destinations must not accept unrelated writes")
        for round_index in occurrences(event, rounds):
            for effect in event.effects:
                for actor in effect.agents or sorted(actors):
                    key = (round_index, effect.kind, actor, effect.symbol)
                    if key in seen:
                        raise ValueError("conflicting simultaneous portfolio effects")
                    seen.add(key)
                    if effect.kind == "risk_change":
                        slopes[actor, effect.symbol] += min(0, effect.delta-effect.jitter)
    if any(s < 0 for s in slopes.values()):
        raise ValueError("risk changes could make marginal values increase; slopes must stay nonnegative")


def schedule(events: list[PortfolioEventConfig], *, seed: int, episode: str, start: int,
             end: int, interval: int, public_source: str, private_sources: dict[str, str]) -> tuple[ScheduledRequest, ...]:
    rounds = (end-start+interval-1)//interval
    changes: dict[int, list[PortfolioEvent]] = {}
    publications = []
    for event in sorted(events, key=lambda e: e.event_id):
        for index in occurrences(event, rounds):
            rng = stream(seed, episode, "portfolio_event:" + event.event_id, "environment", index)
            if rng.randrange(10000) >= event.probability_bps:
                continue
            time = start + index * interval
            for effect_index, effect in enumerate(event.effects):
                rng = stream(seed, episode, f"portfolio_effect:{event.event_id}:{effect_index}", "environment", index)
                delta = effect.delta + rng.randint(-effect.jitter, effect.jitter)
                changes.setdefault(time, []).append(PortfolioEvent(event_id=event.event_id, kind=effect.kind,
                    symbol=effect.symbol, agents=tuple(effect.agents), delta=delta))
            for publication in event.publications:
                destinations = [public_source] if publication.audience == "public" else [private_sources[a]
                    for a in publication.agents] if publication.audience == "private" else [publication.space_id or ""]
                for destination in destinations:
                    due = time + publication.delay_rounds * interval
                    if due < end:
                        publications.append(ScheduledRequest(due_time_us=due, phase=Phase.CONTROL,
                            kind="market.portfolio_news", payload=PortfolioNewsWrite(space_id=destination,
                                news=PortfolioNews(event_id=event.event_id, occurred_at_us=time,
                                    text=publication.text.format(event_id=event.event_id, round=index)))))
    return tuple(ScheduledRequest(due_time_us=time, phase=Phase.CONTROL, kind="market.portfolio_change",
        payload=PortfolioChange(effects=tuple(effects))) for time, effects in sorted(changes.items())) + tuple(publications)


def apply(state: PortfolioState, change: PortfolioChange, time: int) -> tuple[PortfolioState, list[DomainEvent]]:
    values = list(state.values)
    for effect in change.effects:
        for index, value in enumerate(values):
            if value.symbol != effect.symbol or (effect.agents and value.account_id not in effect.agents):
                continue
            if effect.kind == "risk_change":
                values[index] = replace(value, slope_minor=value.slope_minor + effect.delta)
            else:
                delta = effect.delta * value.slope_minor if effect.kind == "target_shift" else effect.delta
                values[index] = replace(value, intercept_minor=value.intercept_minor + delta)
    events = [DomainEvent(kind="market.portfolio_effect", payload=e) for e in change.effects]
    if tuple(values) != state.values:
        period = current_period(state, time)
        if time > state.period_start_us:
            events.append(DomainEvent(kind="market.allocation_period", payload=period))
            state = replace(state, periods=state.periods + (period,), period_index=state.period_index + 1)
        state = baseline(replace(state, values=tuple(values)), time)
    return state, events
