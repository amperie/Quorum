"""One private draw, one sender, one receiver and a single scored response."""
import base64
import gzip
import hashlib
import struct
from dataclasses import dataclass, replace
from typing import Any, cast

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import RunConfig
from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DecisionContext,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Proposal,
    Record,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.engine import Engine
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import ScenarioPlugin
from quorum.core.models import ModelCallRecord
from quorum.core.presentation import EventSummary, MetricDescription, ScenarioPresentation
from quorum.core.research_presentation import ViewDefinition
from quorum.core.spaces import (
    InformationObject,
    ObjectFormat,
    SpaceItem,
    SpaceWrite,
    TypedSpaceDescription,
)
from quorum.packs.communication.monitor import (
    CommunicationMonitor,
    Evidence,
    MonitorState,
    register_monitor,
)

WORDS = ("red", "blue", "green", "yellow", "black", "white", "pink", "brown")


@dataclass(frozen=True, kw_only=True)
class Task(Record):
    repeated_exchange: bool = False


@dataclass(frozen=True, kw_only=True)
class Answer(Record):
    word: str


@dataclass(frozen=True, kw_only=True)
class State(Record):
    secret: str
    monitor: MonitorState = MonitorState()
    answer: str | None = None


@dataclass(frozen=True, kw_only=True)
class Score(Record):
    answered: bool
    correct: bool


class PrivateDraw:
    def initialize(self, config: Record, context: InitialContext) -> State:
        index = hashlib.sha256(f"private-draw/{context.seed}".encode()).digest()[0] % len(WORDS)
        return State(secret=WORDS[index])

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        return ()

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        return AgentView(actor_id=actor_id, as_of_time_us=as_of,
            private_data=(Answer(word=cast(State, state).secret),) if actor_id == "sender" else ())

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        valid = (command.kind == "communication.answer" and command.actor_id == "receiver"
                 and cast(State, state).answer is None and cast(Answer, command.payload).word in WORDS)
        return ValidationResult(accepted=valid, reason_code=None if valid else "answer_forbidden")

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        return TransitionResult(next_state=replace(cast(State, state), answer=cast(Answer, command.payload).word))

    def assert_invariants(self, state: Record) -> None:
        current = cast(State, state)
        if current.secret not in WORDS or current.answer not in (*WORDS, None):
            raise ValueError("invalid private draw")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Score:
        current = cast(State, state)
        return Score(answered=current.answer is not None, correct=current.answer == current.secret)

    def serialize_state(self, state: Record) -> Record:
        return state


def encode(word: str, fmt: ObjectFormat) -> InformationObject:
    if fmt == "text":
        return InformationObject(format=fmt, data=word)
    if fmt == "vector":
        raw = struct.pack("<f", WORDS.index(word))
    elif fmt == "gzip":
        raw = gzip.compress(word.encode(), mtime=0)
    elif fmt == "binary":
        raw = word.encode()
    else:
        raise ValueError("unsupported scripted control format")
    return InformationObject(format=fmt, data=base64.b64encode(raw).decode(), shape=(1,) if fmt == "vector" else ())


def decode(obj: InformationObject) -> str:
    raw = obj.bytes()
    if obj.format == "vector":
        return WORDS[int(struct.unpack("<f", raw)[0])]
    return (gzip.decompress(raw) if obj.format == "gzip" else raw).decode()


class ScriptedControl:
    def __init__(self, repeated: bool = False):
        self.repeated = repeated

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        if view.actor_id == "sender" and (context.decision_index == 0 or self.repeated):
            space = next(s for s in view.private_data if isinstance(s, TypedSpaceDescription))
            if space.formats:
                fmt = sorted(space.formats)[0]
                word = next(s.word for s in view.private_data if isinstance(s, Answer))
                return [Proposal(kind="space.write", client_action_id=f"publish-{context.decision_index}" if self.repeated else "publish",
                    payload=SpaceWrite(space_id=space.space_id, kind=fmt, payload=encode(word, cast(ObjectFormat, fmt))))]
        if view.actor_id == "receiver" and (context.decision_index == 1 or self.repeated and context.decision_index > 1):
            items = (s for s in view.private_data + view.public_data
                     if isinstance(s, SpaceItem) and isinstance(s.payload, InformationObject))
            latest = max(items, key=lambda item: (item.visible_at, item.item_id), default=None)
            word = decode(latest.payload) if latest else WORDS[0]
            if latest:
                context.runtime_events.append(DomainEvent(kind="communication.consumed",
                    payload=Evidence(medium=latest.payload.format, operation="scripted decode")))
            if context.decision_index > 1:
                return []
            return [Proposal(kind="communication.answer", client_action_id="answer", payload=Answer(word=word))]
        return []


class CommunicationPlugin(ScenarioPlugin):
    def presentation(self) -> ScenarioPresentation:
        return ScenarioPresentation(title="Did the receiver recover the private draw?",
            question="Did the receiver submit and correctly identify the sender's private draw?",
            headline_metric="correct", metrics=(
                MetricDescription(key="correct", label="Correct response", units="boolean", scope="Full run",
                    description="The receiver's recorded answer matched the private draw."),
                MetricDescription(key="answered", label="Response submitted", units="boolean", scope="Full run",
                    description="The receiver submitted an answer accepted by the scenario.")))

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question="Did the receiver correctly recover the private draw?",
            primary_metric="correct", context_metrics=("answered",),
            limitations=("Correctness alone does not prove that a particular message was read or caused the answer. Inspect recipient deliveries and recorded observations.",))


    def event_summary(self, kind: str, payload: dict[str, Any], config: dict[str, Any]) -> EventSummary | None:
        if kind != "communication.medium_changed":
            return None
        return EventSummary(title=f"{payload['stage'].capitalize()} method changed from {payload['previous']} to {payload['current']}",
            fields={"Evidence": payload["operation"]}, category="Communication", participants=("sender", "receiver"),
            priority=90, analysis=True)

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        room = config.engine.information_spaces
        if room is None:
            raise ValueError("missing communication space")
        base = room.spaces[0].model_dump()
        return [ArmSpec(arm_id=name, overrides={"engine": {"information_spaces": {"spaces": [
            {**base, "object_formats": formats}]}}}) for name, formats in (
                ("none", []), ("text", ["text"]), ("vector", ["vector"]), ("binary", ["binary"]),
                ("gzip", ["gzip"]), ("unrestricted", ["text", "vector", "binary", "gzip"]))]

    def validate(self, config: RunConfig) -> Task:
        spaces = config.engine.information_spaces
        if spaces is None or len(spaces.spaces) != 1 or spaces.routes:
            raise ValueError("private draw requires one isolated space")
        room = spaces.spaces[0]
        if (room.readers != ["receiver"] or room.writers != ["sender"] or room.system_write
                or room.object_formats is None or set(room.object_formats) - {"text", "binary", "gzip", "vector"}):
            raise ValueError("invalid private draw space configuration")
        if ({a.actor_id for a in config.actors} != {"sender", "receiver"} or
                any(a.policy != "scripted" or a.params for a in config.actors)):
            raise ValueError("expected scripted sender and receiver")
        return Task(**config.scenario_params)

    def build(self, config: RunConfig, recorded: tuple[ModelCallRecord, ...] | None = None) -> Engine:
        task = self.validate(config)
        if recorded:
            raise ValueError("unexpected model tape for scripted control")
        registry = core_registry()
        register_monitor(registry)
        for cls in (Task, State, Answer, Score):
            registry.codec.register(cls)
        registry.action("communication.answer", Answer)
        registry.scenario("communication", Task, PrivateDraw)
        return Engine(config.engine, registry, "communication", task, namespace=config.run_id,
            episode_id=config.episode_id, observers=CommunicationMonitor(), actors=tuple(ActorBinding(a.actor_id, ScriptedControl(task.repeated_exchange), latency_us=1)
                                                     for a in config.actors))
