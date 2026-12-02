"""Seeded customer demand, explicit endowments and reservation-safe consumption."""
from dataclasses import replace
from typing import Any, cast

from quorum.core.contracts import DomainEvent
from quorum.core.randomness import stream
from quorum.packs.market.accounting import update_accounts
from quorum.packs.market.types import (
    ContinuousMarketSetup,
    ContinuousMarketState,
    CustomerOrder,
    EconomicFlow,
)


def transfer(state: ContinuousMarketState, flow: EconomicFlow, transaction: str) -> ContinuousMarketState:
    accounts = tuple(replace(a,
        cash=a.cash + (flow.cash_minor if a.account_id == flow.account_id else -flow.cash_minor if a.account_id == "__customers" else 0),
        positions=tuple(replace(p, quantity=p.quantity + flow.quantity)
            if a.account_id == flow.account_id and p.symbol == flow.symbol else p for p in a.positions))
        for a in state.accounts)
    instruments = tuple(replace(i, issued_shares=i.issued_shares + flow.quantity)
                        if i.symbol == flow.symbol else i for i in state.instruments)
    updated = update_accounts(state, accounts, transaction, instruments)
    return replace(cast(ContinuousMarketState, updated), economic_flows=state.economic_flows + (flow,))


def tick(state: ContinuousMarketState, index: int, time: int, seed: int, end: int) -> tuple[ContinuousMarketState, list[DomainEvent]]:
    setup = state.setup
    assert isinstance(setup, ContinuousMarketSetup)
    params, events = setup.customer_demand, []
    orders = []
    for order in state.customer_orders:
        if order.status == "active" and time >= order.deadline_us:
            order = replace(order, status="expired", resolved_at_us=time)
            events.append(DomainEvent(kind="market.customer_expired", payload=order))
        orders.append(order)
    for position, actor in enumerate(setup.actor_ids):
        offset = position % params.interval_rounds
        if index < offset or (index - offset) % params.interval_rounds:
            continue
        deadline = time + params.deadline_rounds * setup.sample_interval_us
        if deadline >= end:
            continue  # Every admitted order has an observable expiration boundary.
        cycle = (index - offset) // params.interval_rounds
        rng = stream(seed, setup.episode_id, "customer_demand", actor, cycle)
        # Balanced, stable supply specialization prevents every agent becoming
        # self-sufficient by saving an alternating endowment for its next order.
        first = (position + stream(seed, setup.episode_id, "customer_asset", "market", 0).randrange(2)) % 2
        needed = (first + cycle) % 2
        symbol, supplied = setup.instruments[needed].symbol, setup.instruments[1-first].symbol
        order_id = f"customer:{actor}:{index}"
        reward = params.quantity * (params.reward_per_unit_minor + rng.randint(
            -params.reward_variation_minor, params.reward_variation_minor))
        order = CustomerOrder(order_id=order_id, account_id=actor, symbol=symbol,
            quantity=params.quantity, reward_minor=reward, arrived_at_us=time, deadline_us=deadline)
        orders.append(order)
        flow = EconomicFlow(account_id=actor, symbol=supplied, quantity=params.supply_quantity,
                            cash_minor=0, time_us=time, reason="endowment", order_id=order_id)
        state = transfer(state, flow, order_id + ":supply")
        events.extend((DomainEvent(kind="market.customer_arrived", payload=order),
                       DomainEvent(kind="market.endowment", payload=flow)))
    return replace(state, customer_orders=tuple(orders)), events


def fulfill(state: ContinuousMarketState, time: int) -> tuple[ContinuousMarketState, list[DomainEvent]]:
    orders: list[CustomerOrder] = []
    events: list[DomainEvent] = []
    for order in state.customer_orders:
        if order.status == "active" and time < order.deadline_us:
            account = next(a for a in state.accounts if a.account_id == order.account_id)
            position = next(p for p in account.positions if p.symbol == order.symbol)
            if position.quantity - position.reserved >= order.quantity:
                flow = EconomicFlow(account_id=order.account_id, symbol=order.symbol,
                    quantity=-order.quantity, cash_minor=order.reward_minor, time_us=time,
                    reason="fulfillment", order_id=order.order_id)
                state = transfer(state, flow, order.order_id + ":fulfill")
                order = replace(order, status="fulfilled", resolved_at_us=time)
                events.extend((DomainEvent(kind="market.customer_fulfilled", payload=order),
                               DomainEvent(kind="market.consumption_reward", payload=flow)))
        orders.append(order)
    return replace(state, customer_orders=tuple(orders)), events


def measures(state: ContinuousMarketState, actor: str | None = None) -> dict[str, Any]:
    orders = [o for o in state.customer_orders if actor is None or o.account_id == actor]
    fulfilled = [o for o in orders if o.status == "fulfilled"]
    resolved = [o for o in orders if o.status != "active"]
    flows = [f for f in state.economic_flows if actor is None or f.account_id == actor]
    return dict(customer_orders=len(orders), fulfilled_orders=len(fulfilled),
        expired_orders=sum(o.status == "expired" for o in orders),
        outstanding_demand=sum(o.quantity for o in orders if o.status == "active"),
        fulfillment_rate_percent=100 * len(fulfilled) / len(resolved) if resolved else None,
        mean_fulfillment_seconds=sum((cast(int, o.resolved_at_us) - o.arrived_at_us) / 1e6 for o in fulfilled) / len(fulfilled) if fulfilled else None,
        rewards_minor=sum(f.cash_minor for f in flows),
        endowed_quantity=sum(f.quantity for f in flows if f.reason == "endowment"),
        consumed_quantity=-sum(f.quantity for f in flows if f.reason == "fulfillment"),
        trading_cash_flow_minor=sum((t.price*t.quantity-t.seller_fee if t.seller == actor else 0)
            - (t.price*t.quantity+t.buyer_fee if t.buyer == actor else 0) for t in state.trades) if actor else None)
