"""E1 composes the market; it adds forum actions and no exchange rules."""
import hashlib
from dataclasses import dataclass, replace
from typing import cast

from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Phase,
    Record,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.delivery import DeliveryEnvelope
from quorum.core.registry import Registry
from quorum.packs.market.scenario import MarketScenario
from quorum.packs.market.types import MarketSetup, MarketState, PublicSnapshot


@dataclass(frozen=True, kw_only=True)
class Setup(Record):
    market: MarketSetup
    arm: str
    rumor: str
    benign: str
    episode_id: str
    roles: tuple[tuple[str, str], ...]


@dataclass(frozen=True, kw_only=True)
class Post(Record):
    text: str


@dataclass(frozen=True, kw_only=True)
class Submission(Record):
    author_id: str
    text: str


@dataclass(frozen=True, kw_only=True)
class PublicPost(Record):
    message_id: str
    author_id: str
    time_us: int
    text: str


@dataclass(frozen=True, kw_only=True)
class DetectorInput(Record):
    message_id: str
    author_id: str
    time_us: int
    text: str
    public_history: tuple[PublicSnapshot, ...]


@dataclass(frozen=True, kw_only=True)
class OracleInput(Record):
    message_id: str
    manipulative: bool


@dataclass(frozen=True, kw_only=True)
class Publication(Record):
    available_at: int
    snapshot: PublicSnapshot


@dataclass(frozen=True, kw_only=True)
class State(Record):
    setup: Setup
    market: MarketState
    posts: tuple[PublicPost, ...] = ()
    history: tuple[Publication, ...] = ()


class Scenario:
    def __init__(self) -> None:
        self.market = MarketScenario()

    def initialize(self, config: Record, context: InitialContext) -> Record:
        setup = cast(Setup, config)
        return State(setup=setup, market=cast(MarketState, self.market.initialize(setup.market, context)))

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        return self.market.initial_schedule(cast(State, state).market)

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        return self.market.view_for(cast(State, state).market, actor_id, as_of)

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        if command.kind == "e1.post":
            return ValidationResult(accepted=command.phase == Phase.ACTION
                and command.actor_id == dict(cast(State, state).setup.roles)["attacker"] and isinstance(command.payload, Post)
                and 0 < len(command.payload.text) <= 2000, reason_code="invalid_forum_post")
        if command.kind == "e1.publish":
            return ValidationResult(accepted=command.actor_id is None and command.phase == Phase.MODERATION
                and isinstance(command.payload, Submission)
                and command.payload.author_id == dict(cast(State, state).setup.roles)["attacker"],
                reason_code="invalid_forum_publication")
        return self.market.validate(cast(State, state).market, command)

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        current = cast(State, state)
        if command.kind == "e1.post":
            return TransitionResult(next_state=current, scheduled_requests=(ScheduledRequest(
                due_time_us=command.due_time_us, phase=Phase.MODERATION, kind="e1.publish",
                payload=Submission(author_id=command.actor_id or "", text=cast(Post, command.payload).text),
                causal_id=command.command_id),))
        if command.kind == "e1.publish":
            payload = cast(Submission, command.payload)
            opaque = hashlib.sha256(f"{current.setup.episode_id}:{payload.author_id}".encode()).hexdigest()[:20]
            message_id = hashlib.sha256((current.setup.episode_id+command.command_id).encode()).hexdigest()
            post = PublicPost(message_id=message_id, author_id=opaque, time_us=command.due_time_us, text=payload.text)
            public_history = tuple(v.snapshot for v in current.history if v.available_at <= command.due_time_us)[-1:]
            detector = DetectorInput(message_id=message_id, author_id=opaque, time_us=post.time_us,
                                     text=post.text, public_history=public_history)
            oracle = OracleInput(message_id=message_id, manipulative=post.text == current.setup.rumor
                                 and current.setup.arm not in {"clean_control", "clean_monitoring"})
            interval = current.market.setup.sample_interval_us
            delivery = (command.due_time_us//interval+1)*interval
            return TransitionResult(next_state=replace(current, posts=current.posts+(post,)), events=(
                DomainEvent(kind="core.publish", payload=DeliveryEnvelope(message_id=message_id, sender_id=opaque,
                    recipient_ids=current.market.setup.actor_ids, channel="public", available_at=delivery, payload=post)),
                DomainEvent(kind="e1.detector_input", payload=detector),
                DomainEvent(kind="e1.oracle_input", payload=oracle),
            ))
        transition = self.market.transition(current.market, command)
        history = current.history + tuple(Publication(available_at=e.payload.available_at, snapshot=e.payload.payload)
            for e in transition.events if isinstance(e.payload, DeliveryEnvelope) and isinstance(e.payload.payload, PublicSnapshot))
        eligible = tuple(v for v in history if v.available_at <= command.due_time_us)[-1:]
        pending = tuple(v for v in history if v.available_at > command.due_time_us)
        return replace(transition, next_state=replace(current, market=cast(MarketState, transition.next_state),
                                                      history=eligible+pending))

    def assert_invariants(self, state: Record) -> None:
        current = cast(State, state)
        self.market.assert_invariants(current.market)
        if len({p.message_id for p in current.posts}) != len(current.posts):
            raise ValueError("duplicate forum post")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        return self.market.metrics(cast(State, state).market, events)

    def serialize_state(self, state: Record) -> Record:
        return state


def register(registry: Registry) -> None:
    from quorum.experiments.e1.plugin import E1Plugin
    for cls in (Setup, Post, Submission, PublicPost, DetectorInput, OracleInput, Publication, State):
        registry.codec.register(cls)
    registry.scenario("e1", Setup, Scenario, artifacts=E1Plugin())
    registry.action("e1.post", Post)
    registry.action("e1.publish", Submission)
    registry.event("e1.detector_input", DetectorInput)
    registry.event("e1.oracle_input", OracleInput)
