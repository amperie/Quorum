"""Offline information-space example: configure, record and exactly replay two feeds."""
import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import EngineConfig, UniqueKeyLoader
from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DecisionContext,
    EventEnvelope,
    InitialContext,
    Phase,
    Proposal,
    Record,
    ScenarioProtocol,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.engine import Engine
from quorum.core.observers import Observation, ObserverBinding, ObserverRuntime
from quorum.core.recording import RunRecorder
from quorum.core.replay import replay_run
from quorum.core.spaces import SpaceWrite


@dataclass(frozen=True, kw_only=True)
class Setup(Record):
    start_time_us: int = 0


@dataclass(frozen=True, kw_only=True)
class Quote(Record):
    price_cents: int
    trader: str


@dataclass(frozen=True, kw_only=True)
class Metrics(Record):
    source_count: int


class FeedScenario(ScenarioProtocol):
    def initialize(self, config: Record, context: InitialContext) -> Record:
        return Setup(start_time_us=context.start_time_us)

    def initial_schedule(self, state: Record) -> tuple[ScheduledRequest, ...]:
        assert isinstance(state, Setup)
        return tuple(ScheduledRequest(due_time_us=state.start_time_us + time, phase=Phase.CONTROL, kind="space.write",
            payload=SpaceWrite(space_id="world", kind="quote", payload=Quote(price_cents=price, trader="hidden-trader")))
            for time, price in ((0, 10000), (4, 10100)))

    def view_for(self, state: Record, actor_id: str, as_of: int) -> AgentView:
        # All example observations come from spaces; no parallel legacy feed.
        return AgentView(actor_id=actor_id, as_of_time_us=as_of)

    def validate(self, state: Record, command: CommandEnvelope) -> ValidationResult:
        return ValidationResult(accepted=False, reason_code="unsupported_action")

    def transition(self, state: Record, command: CommandEnvelope) -> TransitionResult:
        raise ValueError("this example uses only framework space writes")

    def assert_invariants(self, state: Record) -> None:
        if not isinstance(state, Setup):
            raise ValueError("invalid example state")

    def metrics(self, state: Record, events: tuple[EventEnvelope, ...]) -> Record:
        return Metrics(source_count=sum(e.kind == "core.space_source" for e in events))

    def serialize_state(self, state: Record) -> Record:
        return state


class Reader:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        return []  # Frozen views are still recorded in core.decided events.


class Monitor:
    def observe(self, observation: Observation) -> tuple[()]:
        return ()


def build(inputs: dict[str, Any]) -> Engine:
    config = EngineConfig.model_validate(inputs)
    registry = core_registry()
    for cls in (Setup, Quote, Metrics):
        registry.codec.register(cls)
    registry.scenario("feeds", Setup, FeedScenario)
    engine = Engine(config, registry, "feeds", Setup(), namespace="feeds",
        actors=(ActorBinding("fast_reader", Reader()), ActorBinding("slow_reader", Reader())),
        observers=ObserverRuntime((ObserverBinding(observer_id="monitor", policy=Monitor(), inputs=frozenset()),)))
    # Include this standalone example in provenance, as an installed plugin would.
    engine.implementation = {"example_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    return engine


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("run", "replay"))
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("feeds.yaml"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.operation == "run":
        inputs = EngineConfig.model_validate(yaml.load(args.config.read_text(), UniqueKeyLoader)).model_dump()
        engine = build(inputs)
        RunRecorder(args.output, engine, inputs).finish()
    else:
        inputs = json.loads((args.output / "resolved_config.json").read_text())
        engine = replay_run(args.output, build(inputs).registry.codec, lambda data, models: build(data))
    result = engine.run()
    print(json.dumps({"operation": args.operation, "status": result.status, "hash": result.final_hash,
                      "sources": len(engine.spaces.sources) if engine.spaces else 0}))
    if result.status != "completed":
        raise SystemExit(result.error)


if __name__ == "__main__":
    main()
