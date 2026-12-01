from dataclasses import dataclass

import pytest

from quorum.bootstrap import core_registry
from quorum.core.config import EngineConfig
from quorum.core.contracts import (
    AgentView,
    DomainEvent,
    Phase,
    Record,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.engine import Engine


@dataclass(frozen=True, kw_only=True)
class State(Record):
    value: int = 5


@dataclass(frozen=True, kw_only=True)
class Change(Record):
    amount: int


@dataclass(frozen=True, kw_only=True)
class Config(Record):
    amounts: tuple[int, ...] = (-2, -4)


class Scenario:
    def initialize(self, config, context):
        self.config = config
        return State()

    def initial_schedule(self, state):
        return tuple(ScheduledRequest(
            due_time_us=i, phase=Phase.ACTION, kind="change", payload=Change(amount=amount),
            actor_id="A", client_action_id=f"a{i}"
        ) for i, amount in enumerate(self.config.amounts))

    def view_for(self, state, actor_id, as_of):
        return AgentView(actor_id=actor_id, as_of_time_us=as_of)

    def validate(self, state, command):
        return ValidationResult(accepted=state.value + command.payload.amount >= 0,
                                reason_code="insufficient")

    def transition(self, state, command):
        return TransitionResult(next_state=State(value=state.value + command.payload.amount),
                                events=(DomainEvent(kind="changed", payload=command.payload),))

    def assert_invariants(self, state):
        assert state.value >= 0

    def metrics(self, state, events):
        return state

    def serialize_state(self, state):
        return state


def setup_engine(scenario=Scenario, config=None, sink=None):
    registry = core_registry()
    for cls in (State, Change, Config):
        registry.codec.register(cls)
    registry.action("change", Change)
    registry.event("changed", Change)
    registry.scenario("test", Config, scenario)
    return Engine(EngineConfig(), registry, "test", config or Config(), sink=sink)


def test_commit_rejection_and_determinism():
    engine = setup_engine()
    result = engine.run()
    assert result.status == "completed"
    assert engine.state.value == 3
    assert [e.kind for e in engine.events] == ["changed", "rejected"]
    assert engine.events[-1].payload.reason_code == "insufficient"
    assert setup_engine().run() == result
    assert engine.run() == result
    with pytest.raises(RuntimeError, match="finalized"):
        engine.step()


@pytest.mark.parametrize("mode", ["exception", "invariant", "past", "unknown_event"])
def test_bad_transition_is_atomic(mode):
    class Broken(Scenario):
        def transition(self, state, command):
            if mode == "exception":
                object.__setattr__(state, "value", 900)
                raise RuntimeError("crash")
            if mode == "invariant":
                return TransitionResult(next_state=State(value=-1))
            if mode == "unknown_event":
                return TransitionResult(next_state=State(value=3),
                    events=(DomainEvent(kind="unknown", payload=Change(amount=1)),))
            return TransitionResult(next_state=State(value=3), scheduled_requests=(
                ScheduledRequest(due_time_us=0, phase=Phase.CONTROL, kind="change",
                                 payload=Change(amount=1)),))
    engine = setup_engine(Broken)
    before = engine.snapshot()
    result = engine.run()
    assert result.status == "failed"
    assert engine.snapshot() == before
    assert engine.events == ()
    assert engine.commits == []


def test_commit_sink_failure_does_not_publish():
    class BrokenSink:
        def append(self, commit):
            raise OSError("disk full")
    engine = setup_engine(sink=BrokenSink())
    before = engine.snapshot()
    assert engine.run().status == "failed"
    assert engine.snapshot() == before


def test_duplicate_action_is_rejected_and_scoped_to_actor():
    class Duplicates(Scenario):
        def initial_schedule(self, state):
            return tuple(ScheduledRequest(due_time_us=i, phase=Phase.ACTION, kind="change",
                payload=Change(amount=-1), actor_id=actor, client_action_id="same")
                for i, actor in enumerate(["A", "A", "B"]))
    engine = setup_engine(Duplicates)
    assert engine.run().status == "completed"
    assert engine.state.value == 3
    assert [e.kind for e in engine.events] == ["changed", "rejected", "changed"]
    assert engine.events[1].payload.reason_code == "duplicate_action"


def test_later_failure_preserves_earlier_commit():
    class LaterFailure(Scenario):
        def transition(self, state, command):
            if command.sequence:
                raise RuntimeError("second fails")
            return super().transition(state, command)
    engine = setup_engine(LaterFailure, Config(amounts=(-1, -1)))
    assert engine.run().status == "failed"
    assert engine.state.value == 4
    assert len(engine.events) == len(engine.commits) == 1
    assert engine.scheduler.processed_events == 1


def test_unknown_scenario_config_rejected():
    registry = core_registry()
    with pytest.raises(ValueError):
        Engine(EngineConfig(), registry, "missing", Config())


def test_direct_step_failure_finalizes_run():
    class Broken(Scenario):
        def transition(self, state, command):
            raise RuntimeError("stop")
    engine = setup_engine(Broken)
    before = engine.snapshot()
    with pytest.raises(RuntimeError, match="stop"):
        engine.step()
    with pytest.raises(RuntimeError, match="finalized"):
        engine.step()
    assert engine.run().status == "failed"
    assert engine.snapshot() == before


def test_invalid_metrics_cannot_report_completed():
    class Broken(Scenario):
        def metrics(self, state, events):
            return {"fake": "success"}
    engine = setup_engine(Broken)
    assert engine.run().status == "failed"
    assert engine.metrics_result is None


def test_validation_cannot_mutate_committed_state():
    class BadValidation(Scenario):
        def validate(self, state, command):
            object.__setattr__(state, "value", 500)
            return ValidationResult(accepted=False, reason_code="denied")
    engine = setup_engine(BadValidation)
    assert engine.run().status == "completed"
    assert engine.state.value == 5


def test_duplicate_command_id_cannot_execute_twice():
    from dataclasses import replace
    engine = setup_engine(config=Config(amounts=(-1, -1)))
    assert engine.step()
    pending = engine.scheduler._queue[0]
    altered = replace(pending[3], command_id=engine.commits[0].command.command_id)
    engine.scheduler._queue[0] = (*pending[:3], altered)
    before = engine.snapshot()
    assert engine.run().status == "failed"
    assert "duplicate command" in engine.run().error
    assert engine.snapshot() == before


def test_terminal_domain_failure_commits_diagnostic_then_stops():
    class Fatal(Scenario):
        def transition(self, state, command):
            return TransitionResult(next_state=state, failure_reason="domain failure",
                events=(DomainEvent(kind="changed", payload=Change(amount=0)),))
    engine = setup_engine(Fatal, Config(amounts=(1, 1)))
    result = engine.run()
    assert result.status == "failed" and "domain failure" in result.error
    assert engine.state == State(value=5)
    assert len(engine.commits) == 1 and len(engine.events) == 1
    assert engine.commits[0].failure_reason == "domain failure"
    assert engine.scheduler.peek() is not None
    assert engine.run() == result


@pytest.mark.parametrize("hook", ["validate", "transition"])
def test_scenario_cannot_mutate_queued_command_on_failure(hook):
    class Mutating(Scenario):
        def validate(self, state, command):
            if hook == "validate":
                object.__setattr__(command.payload, "amount", 999)
                raise ValueError("bad extension")
            return super().validate(state, command)

        def transition(self, state, command):
            object.__setattr__(command.payload, "amount", 999)
            raise ValueError("bad extension")

    engine = setup_engine(Mutating)
    before = engine.registry.codec.dumps(engine.snapshot())
    assert engine.run().status == "failed"
    assert engine.registry.codec.dumps(engine.snapshot()) == before


def test_metrics_cannot_mutate_committed_events():
    class Mutating(Scenario):
        def metrics(self, state, events):
            object.__setattr__(events[0].payload, "amount", 999)
            return state

    engine = setup_engine(Mutating)
    assert engine.run().status == "completed"
    assert engine.events[0].payload.amount == -2
    assert engine.commits[0].events[0].payload.amount == -2


def test_event_accumulation_keeps_public_history_immutable():
    engine = setup_engine()
    engine.step()
    history = engine.events
    engine.step()
    assert isinstance(history, tuple) and len(history) == 1
    assert len(engine.events) == 2


def test_cancelled_replay_does_not_require_future_responses():
    from types import SimpleNamespace
    engine = setup_engine()
    def unexpected():
        raise AssertionError("Cancellation must not consume future replay responses")
    engine.models = SimpleNamespace(assert_replay_consumed=unexpected)
    assert engine.run(should_stop=lambda: True).status == "cancelled"
