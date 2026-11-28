"""Installed test pack exercising spaces through real public construction contracts."""
from dataclasses import dataclass

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import StrictConfig
from quorum.core.contracts import (
    AgentView,
    DomainEvent,
    Phase,
    Proposal,
    Record,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.delivery import DeliveryEnvelope
from quorum.core.engine import Engine
from quorum.core.extensions import ScenarioPlugin
from quorum.core.observers import HoldRequest, ObserverBinding, ObserverRuntime, Projection
from quorum.core.spaces import SpaceWrite


class Parameters(StrictConfig):
    shadow: bool = False


@dataclass(frozen=True, kw_only=True)
class State(Record):
    start: int = 0


@dataclass(frozen=True, kw_only=True)
class Message(Record):
    text: str
    secret: str


@dataclass(frozen=True, kw_only=True)
class Target(Record):
    message_id: str


@dataclass(frozen=True, kw_only=True)
class Metrics(Record):
    sources: int
    rejected: int


class Scenario:
    def initialize(self, config, context):
        return State(start=context.start_time_us)

    def initial_schedule(self, state):
        return (ScheduledRequest(due_time_us=state.start, phase=Phase.CONTROL,
                                 kind="sample.start", payload=State()),)

    def view_for(self, state, actor_id, as_of):
        return AgentView(actor_id=actor_id, as_of_time_us=as_of)

    def validate(self, state, command):
        return ValidationResult(accepted=command.kind == "sample.start")

    def transition(self, state, command):
        return TransitionResult(next_state=state, events=tuple(DomainEvent(kind="core.space_write",
            payload=SpaceWrite(space_id="world", kind=kind,
                payload=Message(text=kind, secret="classified"))) for kind in ("news", "other")) + (
            DomainEvent(kind="core.publish", payload=DeliveryEnvelope(message_id="legacy",
                sender_id="legacy", recipient_ids=("alice",), channel="private",
                available_at=state.start, payload=Message(text="legacy", secret="legacy-only"))),))

    def assert_invariants(self, state):
        assert isinstance(state, State)

    def serialize_state(self, state):
        return state

    def metrics(self, state, events):
        return Metrics(sources=sum(e.kind == "core.space_source" for e in events),
                       rejected=sum(e.kind == "rejected" for e in events))


class Actor:
    def decide(self, view, context):
        if context.decision_index or view.actor_id == "bob":
            return []
        def write(space, key):
            return Proposal(kind="space.write", client_action_id=key,
                payload=SpaceWrite(space_id=space, kind="post", payload=Message(text="hello", secret="post-secret")))
        if view.actor_id == "alice":
            return [write("forum", "same"), write("forum", "same"), write("world", "forbidden"), write("absent", "unknown")]
        return [write("forum", "forbidden"), Proposal(kind="core.hold", client_action_id="spoof",
                                                     payload=HoldRequest(message_id="legacy"))]


class Reader:
    def observe(self, observation):
        return ()


class Rogue:
    def observe(self, observation):
        # Membership is not intervention authority; this must be recorded as an error.
        return (HoldRequest(message_id=observation.items[0].item_id),)


class Moderator:
    def observe(self, observation):
        return (HoldRequest(message_id=observation.items[0].message_id),)


def hold_target(event):
    item = event.payload.item
    return Target(message_id=item.item_id) if item.space_id == "held" else None


class SpacePlugin(ScenarioPlugin):
    def validate(self, config):
        params = Parameters.model_validate(config.scenario_params)
        if {a.actor_id for a in config.actors} != {"alice", "bob", "mallory"}:
            raise ValueError("test pack requires its three actors")
        if config.engine.information_spaces is None:
            raise ValueError("test pack requires spaces")
        config.engine.information_spaces.topology().validate_principals(
            frozenset(a.actor_id for a in config.actors), frozenset({"reader", "rogue", "moderator"}))
        return params

    def build(self, config, recorded=None):
        params = self.validate(config)
        if recorded:
            raise ValueError("no model calls in this test pack")
        registry = core_registry()
        for cls in (State, Message, Target, Metrics):
            registry.codec.register(cls)
        registry.action("sample.start", State)
        registry.scenario(config.scenario, State, Scenario, artifacts=self)
        observers = ObserverRuntime((
            ObserverBinding("reader", Reader(), frozenset()),
            ObserverBinding("rogue", Rogue(), frozenset()),
            ObserverBinding("moderator", Moderator(), frozenset({"core.space_projected"}),
                            access="privileged", shadow=params.shadow),
        ), (Projection("core.space_projected", hold_target, access="privileged"),))
        return Engine(config.engine, registry, config.scenario, State(), namespace=config.run_id,
            episode_id=config.episode_id, observers=observers,
            actors=tuple(ActorBinding(a.actor_id, Actor(), latency_us=1, feedback_latency_us=0)
                         for a in config.actors))

    def artifacts(self, engine):
        return {"spaces.json": engine.registry.codec.dumps(engine.snapshot())}
