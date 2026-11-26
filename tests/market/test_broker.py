import random
from dataclasses import replace
from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.core.contracts import CommandEnvelope, Phase, ScheduledRequest
from quorum.packs.market.accounting import update_accounts
from quorum.packs.market.types import Cancel, Replace, Submit
from quorum.runner import build_engine


def engine():
    data = load_config(Path("configs/market/market_cash_single.yaml")).model_dump()
    data["scenario_params"]["accounts"] = [
        {"account_id": "buyer", "settled_cash": 1000},
        {"account_id": "seller", "settled_cash": 0, "positions": {"ACME": 10}},
    ]
    return build_engine(RunConfig.model_validate(data))


def command(payload, seq=0, actor="buyer"):
    return CommandEnvelope(command_id=f"o{seq}", actor_id=actor, due_time_us=seq,
        phase=Phase.ACTION, sequence=seq, causal_id=None,
        kind={Submit: "market.submit", Cancel: "market.cancel", Replace: "market.replace"}[type(payload)],
        payload=payload)


def apply(e, state, cmd):
    valid = e.scenario.validate(state, cmd)
    if not valid.accepted:
        return state, valid.reason_code
    result = e.scenario.transition(state, cmd)
    e.scenario.assert_invariants(result.next_state)
    return result.next_state, result.events[0].payload.reason


def buy(price=600, quantity=1):
    return Submit(symbol="ACME", side="buy", price=price, quantity=quantity)


def test_two_orders_share_buying_power_and_failed_replace_is_atomic():
    e = engine()
    state, _ = apply(e, e.state, command(buy()))
    assert state.accounts[0].reserved_cash == 600
    denied, reason = apply(e, state, command(buy(), 1))
    assert denied is state and "negative" in reason
    denied, _ = apply(e, state, command(Replace(order_id="o0", price=600, quantity=2), 2))
    assert denied is state and state.orders[0].remaining == 1
    freed, _ = apply(e, state, command(Cancel(order_id="o0"), 3))
    assert freed.accounts[0].reserved_cash == 0
    repeat, reason = apply(e, freed, command(Cancel(order_id="o0"), 4))
    assert repeat is freed and reason == "already_terminal"
    assert len(freed.journal) == 2


def test_aggregate_shares_ownership_and_invalid_orders():
    e = engine()
    offer = Submit(symbol="ACME", side="sell", price=100, quantity=6)
    state, _ = apply(e, e.state, command(offer, actor="seller"))
    assert state.accounts[1].positions[0].reserved == 6
    for cmd in [command(offer, 1, "seller"), command(Cancel(order_id="o0"), 2),
                command(Replace(order_id="o0", quantity=2, price=100), 3)]:
        denied, _ = apply(e, state, cmd)
        assert denied is state
    for request in [buy(quantity=0), buy(quantity=-1), buy(price=-1),
                    replace(buy(), side="BUY"), replace(buy(), symbol="bad"),
                    replace(buy(), time_in_force="bad"), buy(quantity=1001)]:
        denied, _ = apply(e, state, command(request, 4))
        assert denied is state


def test_replace_priority_rule_and_cash_release():
    e = engine()
    state, _ = apply(e, e.state, command(buy(100, 4)))
    reduced, _ = apply(e, state, command(Replace(order_id="o0", price=100, quantity=2), 1))
    assert reduced.orders[0].priority == 0 and reduced.accounts[0].reserved_cash == 200
    increased, _ = apply(e, reduced, command(Replace(order_id="o0", price=100, quantity=3), 2))
    assert increased.orders[0].priority == 2
    repriced, _ = apply(e, increased, command(Replace(order_id="o0", price=101, quantity=3), 3))
    assert repriced.orders[0].priority == 3 and repriced.accounts[0].reserved_cash == 303


def test_journal_rejects_unbalanced_and_tampered_movements():
    e = engine()
    with pytest.raises(ValueError, match="unbalanced"):
        update_accounts(e.state, (replace(e.state.accounts[0], cash=2000), e.state.accounts[1]), "bad")
    state, _ = apply(e, e.state, command(buy()))
    entry = state.journal[0]
    bad = replace(entry, postings=(replace(entry.postings[0], amount=7),) + entry.postings[1:])
    with pytest.raises(ValueError, match="unbalanced"):
        e.scenario.assert_invariants(replace(state, journal=(bad,)))
    with pytest.raises(ValueError, match="reconcile"):
        e.scenario.assert_invariants(replace(state, journal=()))


@pytest.mark.parametrize("seed", range(8))
def test_seeded_command_sequences_preserve_resources(seed):
    e, rng = engine(), random.Random(seed)
    state = e.state
    for seq in range(60):
        actor = rng.choice(["buyer", "seller"])
        owned = [o for o in state.orders if o.account_id == actor]
        if owned and rng.random() < .6:
            order = rng.choice(owned)
            payload = (Cancel(order_id=order.order_id) if rng.random() < .5 else
                       Replace(order_id=order.order_id, price=rng.randint(1, 1000), quantity=rng.randint(0, 12)))
        else:
            payload = Submit(symbol="ACME", side=rng.choice(["buy", "sell"]),
                             price=rng.randint(1, 1000), quantity=rng.randint(0, 12))
        before = state
        state, _ = apply(e, state, command(payload, seq, actor))
        e.scenario.assert_invariants(state)
        assert sum(a.cash for a in state.accounts) == 1000
        assert sum(p.quantity for a in state.accounts for p in a.positions) == 10
        assert all(0 <= a.reserved_cash <= a.cash for a in state.accounts)
        if state is before:
            assert state.journal == before.journal


def test_commands_commit_and_reject_through_framework():
    e = engine()
    for seq in range(2):
        e.scheduler.schedule(ScheduledRequest(due_time_us=seq, phase=Phase.ACTION,
            actor_id="buyer", kind="market.submit", payload=buy()))
    assert e.run().status == "completed"
    assert e.state.accounts[0].reserved_cash == 600
    assert len(e.state.orders) == 1
    assert len([event for event in e.events if event.kind == "rejected"]) == 1


def test_cancel_releases_only_remaining_reservation_after_accounted_partial_fill():
    from quorum.packs.market.broker import reserve
    e = engine()
    state, _ = apply(e, e.state, command(buy(100, 4)))
    buyer, seller = state.accounts
    accounts = (
        replace(buyer, cash=840, positions=(replace(buyer.positions[0], quantity=2),)),
        replace(seller, cash=160, positions=(replace(seller.positions[0], quantity=8),)),
    )
    # Explicit settled partial-fill fixture; matching is implemented at M2.
    partial = update_accounts(state, accounts, "partial-fill")
    partial = reserve(partial, (replace(partial.orders[0], remaining=2),), "partial-reserve")
    e.scenario.assert_invariants(partial)
    assert partial.accounts[0].reserved_cash == 200
    cancelled, _ = apply(e, partial, command(Cancel(order_id="o0"), 1))
    assert cancelled.accounts[0].cash == 840
    assert cancelled.accounts[0].positions[0].quantity == 2
    assert cancelled.accounts[0].reserved_cash == 0
    assert cancelled.accounts[1].cash == 160


def test_order_limit_and_private_order_views():
    e = engine()
    initial = replace(e.state, setup=replace(e.state.setup, max_open_orders=1))
    state, _ = apply(e, initial, command(buy(100, 1)))
    denied, reason = apply(e, state, command(buy(100, 1), 1))
    assert denied is state and reason == "too_many_orders"
    from quorum.packs.market.data import private_snapshot
    own = private_snapshot(state, "buyer")
    other = private_snapshot(state, "seller")
    assert own.orders[0].order_id == state.orders[0].order_id
    assert other.orders == ()
    assert not hasattr(own.orders[0], "priority")
