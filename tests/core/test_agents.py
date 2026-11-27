from dataclasses import dataclass

import pytest
from test_engine import Change, Config, Scenario, State, setup_engine

from quorum.core.agents import ActorBinding, TurnContext, decide_all
from quorum.core.config import EngineConfig
from quorum.core.contracts import AgentView, DomainEvent, Phase, Proposal, Record, ScheduledRequest
from quorum.core.delivery import DeliveryEnvelope
from quorum.core.engine import Engine


class EmptyScenario(Scenario):
    def initial_schedule(self, state):
        return ()

    def view_for(self, state, actor_id, as_of):
        return AgentView(actor_id=actor_id, as_of_time_us=as_of, private_data=(state,))


class Buyer:
    def decide(self, view, context):
        if context.decision_index:
            return []
        return [Proposal(kind="change", payload=Change(amount=-4), client_action_id="buy")]


def build(bindings, scenario=EmptyScenario, engine_config=None):
    base = setup_engine(scenario)
    return Engine(engine_config or EngineConfig(), base.registry, "test", Config(), actors=bindings)


def test_frozen_views_and_arrival_revalidation():
    engine = build((ActorBinding("A", Buyer()), ActorBinding("B", Buyer())))
    assert engine.run().status == "completed"
    first = next(e.payload for e in engine.events if e.kind == "core.decided")
    assert [view.private_data[0].value for view in first.views] == [5, 5]
    assert engine.state.value == 1
    assert len([e for e in engine.events if e.kind == "changed"]) == 1
    assert len([e for e in engine.events if e.kind == "rejected"]) == 1
    assert all(c.command.actor_id in {"A", "B"} for c in engine.commits
               if c.command.kind == "change")


def test_binding_order_cannot_change_decisions():
    one = build((ActorBinding("A", Buyer()), ActorBinding("B", Buyer())))
    two = build((ActorBinding("B", Buyer()), ActorBinding("A", Buyer())))
    assert one.run().final_hash == two.run().final_hash
    assert one.commits == two.commits
    def actions(e):
        return [c.command.actor_id for c in e.commits if c.command.kind == "change"]
    assert actions(one) == actions(two)


class Idle:
    def decide(self, view, context):
        return []


def test_delivery_integrates_with_decision_boundary():
    class Publisher(EmptyScenario):
        def initial_schedule(self, state):
            return (ScheduledRequest(due_time_us=0, phase=Phase.MODERATION,
                kind="change", payload=Change(amount=0)),)

        def transition(self, state, command):
            from quorum.core.contracts import TransitionResult
            return TransitionResult(next_state=state, events=(
                DomainEvent(kind="core.publish", payload=DeliveryEnvelope(
                    message_id="private1", sender_id="system", recipient_ids=("A",),
                    channel="private", available_at=10, payload=Change(amount=7))),
                DomainEvent(kind="core.publish", payload=DeliveryEnvelope(
                    message_id="public1", sender_id="system", recipient_ids=("A", "B"),
                    channel="public", available_at=10, payload=Change(amount=8))),
            ))
    engine = build((ActorBinding("A", Idle()), ActorBinding("B", Idle())), Publisher)
    assert engine.run().status == "completed"
    batches = [e.payload for e in engine.events if e.kind == "core.decided"]
    for view in batches[0].views:
        assert not view.public_data
        assert view.private_data == (State(),)
    views = {v.actor_id: v for v in batches[1].views}
    assert views["A"].private_data == (State(), Change(amount=7))
    assert views["B"].private_data == (State(),)
    assert views["A"].public_data == views["B"].public_data == (Change(amount=8),)


@pytest.mark.parametrize("behavior", ["exception", "nonlist", "malformed", "spoof", "core", "oversize"])
def test_bad_policy_is_recorded_without_action(behavior):
    @dataclass(frozen=True, kw_only=True)
    class Spoof(Record):
        actor_id: str

    class Bad:
        def decide(self, view, context):
            if behavior == "exception":
                raise ValueError("private provider details")
            if behavior == "nonlist":
                return ()
            if behavior == "malformed":
                return [{"actor_id": "victim"}]
            if behavior == "spoof":
                return [Proposal(kind="change", payload=Spoof(actor_id="victim"), client_action_id="x")]
            kind = "core.decide" if behavior == "core" else "change"
            return [Proposal(kind=kind, payload=Change(amount=-1), client_action_id="x" * 20000)]
    engine = build((ActorBinding("A", Bad()),))
    assert engine.run().status == "completed"
    assert engine.state.value == 5
    assert len([e for e in engine.events if e.kind == "core.agent_issue"]) == 3
    assert "private provider details" not in engine.registry.codec.dumps(engine.events)


def test_count_limit_keeps_declared_prefix():
    class Many:
        def decide(self, view, context):
            return [Proposal(kind="change", payload=Change(amount=-1), client_action_id=str(i))
                    for i in range(3)]
    engine = build((ActorBinding("A", Many()),),
                   engine_config=EngineConfig(end_time_us=5, max_proposals_per_decision=2))
    assert engine.run().status == "completed"
    assert engine.state.value == 3
    issues = [e.payload for e in engine.events if e.kind == "core.agent_issue"]
    assert len(issues) == 1 and issues[0].reason_code == "proposal_limit"


def test_policy_cannot_mutate_other_views_or_state():
    class Mutator:
        def decide(self, view, context):
            object.__setattr__(view.private_data[0], "value", 999)
            return []
    engine = build((ActorBinding("A", Mutator()), ActorBinding("B", Idle())))
    assert engine.run().status == "completed"
    assert engine.state.value == 5
    for event in engine.events:
        if event.kind == "core.decided":
            assert all(v.private_data == (State(),) for v in event.payload.views)


def test_identity_mismatch_and_invalid_latency_rejected():
    with pytest.raises(ValueError):
        ActorBinding("A", Idle(), latency_us=True)
    with pytest.raises(ValueError):
        ActorBinding("A", Idle(), latency_us=-1)
    engine = setup_engine()
    with pytest.raises(ValueError):
        decide_all((ActorBinding("A", Idle()),), (AgentView(actor_id="B", as_of_time_us=0),),
                   EngineConfig(), engine.registry, TurnContext(time_us=0, decision_index=0))


def test_duplicate_and_wrong_time_views_are_rejected():
    engine = setup_engine()
    binding = (ActorBinding("A", Idle()),)
    view = AgentView(actor_id="A", as_of_time_us=0)
    for views in [(view, view), (AgentView(actor_id="A", as_of_time_us=1),)]:
        with pytest.raises(ValueError):
            decide_all(binding, views, EngineConfig(), engine.registry,
                       TurnContext(time_us=0, decision_index=0))


def test_failed_publication_rolls_back_domain_and_delivery_state():
    class Broken(EmptyScenario):
        def initial_schedule(self, state):
            return (ScheduledRequest(due_time_us=10, phase=Phase.ACTION,
                kind="change", payload=Change(amount=-1)),)
        def transition(self, state, command):
            from quorum.core.contracts import TransitionResult
            return TransitionResult(next_state=State(value=4), events=(
                DomainEvent(kind="core.publish", payload=DeliveryEnvelope(
                    message_id="past", sender_id="system", recipient_ids=("A",),
                    channel="private", available_at=9, payload=Change(amount=1))),))
    engine = build((ActorBinding("A", Idle()),), Broken)
    engine.step()
    before = engine.snapshot()
    # Decision at 10 may commit first; the failed action must not change financial/delivery state.
    assert engine.run().status == "failed"
    assert engine.state == before.state
    assert engine.delivery == before.delivery
    assert not any(e.kind == "core.publish" for e in engine.events)
