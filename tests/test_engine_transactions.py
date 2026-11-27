from copy import deepcopy

import pytest

from core.contracts import EngineConfig, Frozen, ScheduledRequest, TransitionResult, DomainEvent, ValidationResult
from core.engine import Engine, EngineFault
from core.recording import EngineRecorder
from core.storage import StorageConfig, create_backend
from tests.storage_contract import seed


class Amount(Frozen):
    amount: int


class CounterScenario:
    version = "1"
    actions = {"add": Amount}

    def initialize(self, config): return {"count": 0}
    def initial_schedule(self, state, config):
        return [ScheduledRequest(due_time_us=t, phase=4, kind="add", payload={"amount": n}) for t, n in [(0, 2), (10, -1), (30, 10)]]
    def validate(self, state, command): return ValidationResult(accepted=command.payload["amount"] >= 0, reason="negative")
    def transition(self, state, command):
        state["count"] += command.payload["amount"]
        return TransitionResult(next_state=state, events=[DomainEvent(kind="added")])
    def assert_invariants(self, state): assert state["count"] >= 0
    def serialize_state(self, state): return state


class MemoryRecorder:
    def __init__(self): self.records = []
    def write(self, candidate, record, calls): self.records.append(deepcopy(record))


def test_horizon_rejection_and_independent_hashes():
    records = []
    for _ in range(2):
        recorder = MemoryRecorder()
        engine = Engine(EngineConfig(), CounterScenario(), recorder)
        assert engine.run()["domain"] == {"count": 2}
        assert engine.snapshot["processed"] == 2
        assert recorder.records[-1]["outcome"] == "negative"
        records.append(recorder.records)
    assert records[0] == records[1]


@pytest.mark.parametrize("failure", ["handler", "invariant", "schedule"])
def test_candidate_failure_rolls_back_state_and_queue(failure):
    scenario = CounterScenario()
    engine = Engine(EngineConfig(), scenario, MemoryRecorder())
    engine.initialize()
    before = deepcopy(engine.snapshot)
    def transition(state, command):
        state["count"] = -10 if failure == "invariant" else 10
        if failure == "handler": raise RuntimeError("injected")
        requests = [ScheduledRequest(due_time_us=0, phase=0, kind="add", payload={"amount": 1})] if failure == "schedule" else []
        return TransitionResult(next_state=state, scheduled_requests=requests)
    scenario.transition = transition
    with pytest.raises(EngineFault): engine.step()
    assert engine.snapshot == before and engine.sequence == 1


def test_lost_ack_retries_the_same_transition_without_reexecution(tmp_path, monkeypatch):
    with create_backend(StorageConfig(file={"root": tmp_path})) as backend:
        _, _, run = seed(backend)
        engine = Engine(EngineConfig(), CounterScenario(), EngineRecorder(backend, run.id))
        engine.initialize()
        original = backend.commit_transition
        def lost(batch, **kwargs):
            original(batch, **kwargs)
            raise OSError("lost acknowledgement")
        monkeypatch.setattr(backend, "commit_transition", lost)
        before = deepcopy(engine.snapshot)
        with pytest.raises(OSError): engine.step()
        assert engine.snapshot == before
        with pytest.raises(EngineFault): engine.step()
        monkeypatch.setattr(backend, "commit_transition", original)
        engine.scenario.transition = lambda *args: (_ for _ in ()).throw(AssertionError("must not rerun"))
        engine.retry_pending()
        assert engine.snapshot["domain"]["count"] == 2
        assert backend.get_run(run.id)["last_commit_seq"] == 2


def test_event_limit_stops_same_time_cycle():
    scenario = CounterScenario()
    scenario.transition = lambda state, cmd: TransitionResult(next_state=state, scheduled_requests=[
        ScheduledRequest(due_time_us=cmd.due_time_us, phase=cmd.phase, kind="add", payload={"amount": 1})])
    engine = Engine(EngineConfig(max_events=4), scenario, MemoryRecorder())
    with pytest.raises(EngineFault, match="Maximum"):
        engine.run()
    assert engine.snapshot["processed"] == 4


def test_non_success_receipt_never_publishes():
    from core.recording import RecordingAdapter
    from core.storage.models import CommitBatch, Receipt, uid
    class PendingStore:
        def commit_transition(self, *args, **kwargs): return Receipt(operation_id=uid(), state="pending")
    run_id = uid()
    recorder = RecordingAdapter(PendingStore(), run_id, "old")
    with pytest.raises(ValueError):
        recorder.commit(CommitBatch(run_id=run_id, seq=1, expected_revision=1, sim_time_us=0, state_hash="new"), "new", key="key")
    assert recorder.state == "old"
