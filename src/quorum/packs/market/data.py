"""Explicit public/private projections delivered through the framework router."""
from dataclasses import fields, replace
from typing import Literal

from quorum.core.contracts import CommandEnvelope, DomainEvent, Phase, Record
from quorum.core.delivery import DeliveryEnvelope
from quorum.core.randomness import stream
from quorum.core.spaces import SpaceWrite
from quorum.packs.market.controls import bounds, status
from quorum.packs.market.types import (
    ContinuousMarketState,
    DemandSnapshot,
    DepthLevel,
    MarketState,
    OwnOrder,
    OwnVolume,
    PortfolioState,
    PortfolioTradingSnapshot,
    PrivateRevision,
    PrivateSnapshot,
    PrivateValues,
    PrivateValueSetup,
    PublicAsset,
    PublicSnapshot,
    PublicTrade,
    Sample,
    SpaceMarketSetup,
    ValueSignal,
)


def public_snapshot(state: MarketState, time: int) -> PublicSnapshot:
    assets = []
    for instrument in state.instruments:
        levels = []
        for side in ("buy", "sell"):
            quantities: dict[int, int] = {}
            for o in state.orders:
                if o.symbol == instrument.symbol and o.side == side and o.status == "open":
                    quantities[o.price] = quantities.get(o.price, 0) + o.remaining
            levels.append(tuple(DepthLevel(price=p, quantity=quantities[p])
                for p in sorted(quantities, reverse=side == "buy")[:state.setup.data.depth_levels]))
        current = status(state, instrument.symbol)
        assets.append(PublicAsset(asset_id=instrument.symbol, ticker=instrument.ticker or instrument.symbol,
            phase=current.phase, tick_size=instrument.tick_size, lot_size=instrument.lot_size,
            unit_factor=instrument.unit_factor, last_price=current.last_price, bids=levels[0], asks=levels[1]))
    limit = state.setup.data.history_limit
    trades = tuple(PublicTrade(time_us=t.time_us, asset_id=t.symbol, ticker=t.ticker,
        price=t.price, quantity=t.quantity, unit_factor=t.unit_factor) for t in state.trades[-limit:])
    return PublicSnapshot(time_us=time, assets=tuple(assets), trades=trades,
        samples=state.samples[-limit*len(state.instruments):], announcements=state.announcements[-limit:])


def private_snapshot(state: MarketState, actor: str, time: int = 0, revision: int = 0) -> PrivateSnapshot:
    account = next(a for a in state.accounts if a.account_id == actor)
    own = [o for o in state.orders if o.account_id == actor]
    active = [o for o in own if o.status in {"open", "dormant", "pending"}]
    terminal = [o for o in own if o.status not in {"open", "dormant", "pending"}][-state.setup.data.history_limit:]
    orders = tuple(OwnOrder(order_id=o.order_id, client_action_id=o.client_action_id, asset_id=o.symbol,
        side=o.side, price=o.price, remaining=o.remaining, filled_quantity=o.filled_quantity,
        status=o.status, order_type=o.order_type, time_in_force=o.time_in_force) for o in active + terminal)
    volumes = tuple(OwnVolume(asset_id=i.symbol,
        bought=sum(t.quantity*i.unit_factor//t.unit_factor for t in state.trades if t.symbol == i.symbol and t.buyer == actor),
        sold=sum(t.quantity*i.unit_factor//t.unit_factor for t in state.trades if t.symbol == i.symbol and t.seller == actor))
        for i in state.instruments)
    snapshot = PrivateSnapshot(time_us=time, revision=revision, account=account, orders=orders, volumes=volumes,
        stock_loans=tuple(v for v in state.stock_loans if v.quantity and actor in {v.lender, v.borrower}),
        cash_loans=tuple(v for v in state.cash_loans if v.principal and actor in {v.lender, v.borrower}))
    if isinstance(state, ContinuousMarketState):
        own_demand = [o for o in state.customer_orders if o.account_id == actor]
        return DemandSnapshot(**{f.name: getattr(snapshot, f.name) for f in fields(snapshot)},
            customer_orders=tuple(o for o in own_demand if o.status == "active") +
                tuple(o for o in own_demand if o.status != "active")[-state.setup.data.history_limit:],
            recent_flows=tuple(f for f in state.economic_flows if f.account_id == actor)[-state.setup.data.history_limit:])
    if isinstance(state, PortfolioState):
        return PortfolioTradingSnapshot(**{f.name: getattr(snapshot, f.name) for f in fields(snapshot)},
            values=tuple(v for v in state.values if v.account_id == actor),
            max_open_orders=state.setup.max_open_orders,
            max_order_quantity=state.setup.max_order_quantity,
            hard_collar_bps=state.setup.hard_collar_bps,
            order_lifetime_us=getattr(state.setup, 'order_lifetime_us', 0),
            price_bounds=tuple((i.symbol,*bounds(state,i.symbol)) for i in state.instruments))
    return snapshot


def publish(previous: MarketState, state: MarketState, command: CommandEnvelope, seed: int) -> tuple[MarketState, tuple[DomainEvent, ...]]:
    if not state.setup.actor_ids:
        return state, ()
    events = []
    def emit(payload: Record, recipients: tuple[str, ...], channel: Literal["public", "private"], latency: int, key: str) -> None:
        if isinstance(state.setup, SpaceMarketSetup):
            source = state.setup.public_source if channel == "public" else dict(state.setup.private_sources)[recipients[0]]
            events.append(DomainEvent(kind="core.space_write", payload=SpaceWrite(
                space_id=source, kind="market." + key, payload=payload)))
            return
        available = max(command.due_time_us + latency, command.due_time_us + (1 if command.phase > Phase.DELIVERY else 0))
        events.append(DomainEvent(kind="core.publish", payload=DeliveryEnvelope(
            message_id=command.command_id + ":feed:" + key + ":" + (recipients[0] if channel == "private" else "all"),
            sender_id="exchange", recipient_ids=recipients, channel=channel, available_at=available,
            payload=payload, stream_key=key)))
    force = command.kind == "market.feed"
    if force and isinstance(state.setup, PrivateValueSetup):
        for actor in state.setup.actor_ids:
            schedules = tuple(v for v in state.setup.private_values if v.account_id == actor)
            if schedules:
                emit(PrivateValues(schedules=schedules), (actor,), "private",
                     state.setup.data.private_latency_us, "private_values")
    public = public_snapshot(state, 0)
    if force or public != public_snapshot(previous, 0):
        emit(replace(public, time_us=command.due_time_us), state.setup.actor_ids, "public",
             state.setup.data.public_latency_us, "market")
    revisions = {v.actor_id: v.revision for v in previous.private_revisions}
    for actor in state.setup.actor_ids:
        revision = revisions.get(actor, 0)
        before = private_snapshot(previous, actor)
        current = private_snapshot(state, actor)
        if force or current != before:
            revision += 1
            emit(replace(current, time_us=command.due_time_us, revision=revision), (actor,), "private",
                 state.setup.data.private_latency_us, "account")
        revisions[actor] = revision
    if force or command.kind == "market.sample":
        index = command.payload.index+1 if isinstance(command.payload, Sample) else 0
        for spec in state.setup.signal_specs:
            values = []
            for value in state.fundamentals:
                if spec.symbols and value.symbol not in spec.symbols:
                    continue
                instrument = next(i for i in state.instruments if i.symbol == value.symbol)
                rng = stream(seed, state.setup.episode_id, "market_signal:"+value.symbol, spec.actor_id, index)
                price = max(instrument.tick_size, value.price + rng.randint(-spec.noise_ticks, spec.noise_ticks)*instrument.tick_size)
                values.append(replace(value, price=price))
            emit(ValueSignal(time_us=command.due_time_us, values=tuple(values)), (spec.actor_id,), "private",
                 state.setup.data.private_latency_us, "signal")
    return replace(state, private_revisions=tuple(PrivateRevision(actor_id=a, revision=revisions[a])
                   for a in state.setup.actor_ids)), tuple(events)
