from dataclasses import dataclass

import pytest
from test_agents import EmptyScenario, Idle
from test_delivery import message
from test_engine import Change, Config, setup_engine

from quorum.core.agents import ActorBinding
from quorum.core.config import EngineConfig
from quorum.core.contracts import DomainEvent, Phase, Record, ScheduledRequest, TransitionResult
from quorum.core.delivery import DeliveryEnvelope, DeliveryState, DeliveryStore, hold
from quorum.core.engine import Engine
from quorum.core.observers import (
    HoldRequest,
    ObserverBinding,
    ObserverRuntime,
    Projection,
)


@dataclass(frozen=True, kw_only=True)
class PublicPost(Record):
    message_id: str
    text: str


def project_post(event):
    message = event.payload
    if message.channel != "public":
        return None
    return PublicPost(message_id=message.message_id, text="public notice")


class HoldPolicy:
    def observe(self, observation):
        return tuple(HoldRequest(message_id=item.message_id) for item in observation.items)


class Publisher(EmptyScenario):
    def initial_schedule(self, state):
        return (ScheduledRequest(due_time_us=10, phase=Phase.ACTION,
            kind="change", payload=Change(amount=0)),)

    def transition(self, state, command):
        return TransitionResult(next_state=state, events=(DomainEvent(kind="core.publish",
            payload=DeliveryEnvelope(message_id="notice", sender_id="system",
                recipient_ids=("A",), channel="public", available_at=20,
                payload=Change(amount=42))),))


def configured(policy=None, shadow=False):
    registry = setup_engine(Publisher).registry
    registry.codec.register(PublicPost)
    runtime = ObserverRuntime(
        (ObserverBinding("monitor", policy or HoldPolicy(), frozenset({"core.publish"}), shadow=shadow),),
        (Projection("core.publish", project_post),))
    return Engine(EngineConfig(), registry, "test", Config(),
                  actors=(ActorBinding("A", Idle()),), observers=runtime)


def test_hold_prevents_first_delivery_without_changing_domain():
    engine = configured()
    assert engine.run().status == "completed"
    assert engine.state.value == 5
    assert engine.delivery.entries[0].status == "held"
    assert not any(e.kind == "core.delivered" for e in engine.events)
    assert any(e.kind == "core.delivery_skipped" for e in engine.events)
    holds = [e for e in engine.events if e.kind == "core.held"]
    assert len(holds) == 1 and holds[0].time_us == 10 and holds[0].payload.applied
    final = [e.payload for e in engine.events if e.kind == "core.decided"][-1]
    assert not final.views[0].public_data


def test_shadow_decides_but_delivers():
    engine = configured(shadow=True)
    assert engine.run().status == "completed"
    assert engine.delivery.entries[0].status == "delivered"
    assert not any(e.kind == "core.held" for e in engine.events)
    observed = next(e.payload for e in engine.events if e.kind == "core.observed")
    assert observed.shadow and len(observed.requests) == 1


def test_too_late_and_repeat_hold_have_explicit_outcomes():
    state = DeliveryStore.publish(DeliveryState(), message(), frozenset({"A", "B"}))
    assert hold(state, "absent").reason_code == "not_found"
    held = hold(state, "m1")
    assert held.applied
    assert hold(held.state, "m1").reason_code == "already_held"
    delivered = DeliveryStore.deliver(state, "m1", 20)
    assert hold(delivered, "m1").reason_code == "too_late"
    assert hold(delivered, "m1").state == delivered


def test_observer_sees_projection_only():
    observed = []
    class Inspect:
        def observe(self, observation):
            observed.append(observation)
            assert not hasattr(observation, "state")
            assert not hasattr(observation, "actor_id")
            assert observation.items == (PublicPost(message_id="notice", text="public notice"),)
            return ()
    engine = configured(Inspect())
    assert engine.run().status == "completed"
    assert len(observed) == 1


def test_access_contracts_fail_before_execution():
    with pytest.raises(ValueError, match="privileged"):
        ObserverRuntime(
            (ObserverBinding("monitor", HoldPolicy(), frozenset({"secret"})),),
            (Projection("secret", lambda event: event.payload, access="privileged"),))
    with pytest.raises(ValueError, match="unknown"):
        ObserverRuntime((ObserverBinding("monitor", HoldPolicy(), frozenset({"unknown"})),))


@pytest.mark.parametrize("malformed", [False, True])
def test_observer_failure_is_recorded_and_defaults_to_allow(malformed):
    class Bad:
        def observe(self, observation):
            if malformed:
                return [{"message_id": "notice"}]
            raise RuntimeError("private failure details")
    engine = configured(Bad())
    assert engine.run().status == "completed"
    assert engine.delivery.entries[0].status == "delivered"
    outcome = next(e.payload for e in engine.events if e.kind == "core.observed")
    assert outcome.error == "observer_error"
    assert not outcome.requests


def test_observer_cannot_hold_an_unseen_target():
    class Guessing:
        def observe(self, observation):
            return (HoldRequest(message_id="private-secret"),)
    engine = configured(Guessing())
    assert engine.run().status == "completed"
    assert engine.delivery.entries[0].status == "delivered"
    assert not any(e.kind == "core.held" for e in engine.events)
    assert next(e.payload for e in engine.events if e.kind == "core.observed").error == "observer_error"


def test_invalid_access_level_cannot_bypass_contract():
    with pytest.raises(ValueError, match="access"):
        ObserverRuntime((ObserverBinding("x", HoldPolicy(), frozenset({"secret"}), access="typo"),),
                        (Projection("secret", lambda event: event.payload, access="privileged"),))
