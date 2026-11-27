from dataclasses import dataclass

import pytest

from quorum.core.config import EngineConfig
from quorum.core.contracts import Phase, Record, ScheduledRequest
from quorum.core.scheduler import Scheduler


@dataclass(frozen=True, kw_only=True)
class Tick(Record):
    label: str = "tick"


def request(time, phase=Phase.ACTION):
    return ScheduledRequest(due_time_us=time, phase=phase, kind="tick", payload=Tick())


def test_time_phase_sequence_order():
    scheduler = Scheduler(EngineConfig(end_time_us=100))
    inputs = [(20, Phase.ACTION), (10, Phase.ACTION), (10, Phase.DELIVERY),
              (10, Phase.ACTION), (30, Phase.CONTROL)]
    for time, phase in inputs:
        scheduler.schedule(request(time, phase))
    result = [scheduler.pop() for _ in inputs]
    assert [(e.due_time_us, e.phase, e.sequence) for e in result] == [
        (10, Phase.DELIVERY, 2), (10, Phase.ACTION, 1), (10, Phase.ACTION, 3),
        (20, Phase.ACTION, 0), (30, Phase.CONTROL, 4),
    ]


def test_past_rejection_does_not_consume_sequence():
    scheduler = Scheduler(EngineConfig())
    scheduler.schedule(request(10))
    scheduler.pop()
    before = scheduler.snapshot()
    for item in [request(9), request(10, Phase.DELIVERY)]:
        with pytest.raises(ValueError, match="past"):
            scheduler.schedule(item)
        assert scheduler.snapshot() == before
    later = scheduler.schedule(request(10))
    assert later.sequence == 1
    assert scheduler.pop() == later


def test_horizon_keeps_future_events_and_empty_is_normal():
    scheduler = Scheduler(EngineConfig(end_time_us=20))
    assert scheduler.pop() is None
    scheduler.schedule(request(19))
    at_end = scheduler.schedule(request(20))
    scheduler.schedule(request(21))
    assert scheduler.pop().due_time_us == 19
    before = scheduler.snapshot()
    assert scheduler.pop() is None
    assert scheduler.peek() == at_end
    assert scheduler.snapshot() == before


def test_same_time_cycle_is_bounded():
    scheduler = Scheduler(EngineConfig(max_events=3))
    scheduler.schedule(request(0))
    for _ in range(3):
        assert scheduler.pop() is not None
        scheduler.schedule(request(0))
    before = scheduler.snapshot()
    with pytest.raises(RuntimeError, match="max_events"):
        scheduler.pop()
    assert scheduler.snapshot() == before


def test_budget_at_completed_horizon_does_not_fail():
    scheduler = Scheduler(EngineConfig(max_events=1, end_time_us=20))
    scheduler.schedule(request(10))
    scheduler.schedule(request(20))
    scheduler.pop()
    assert scheduler.pop() is None


def test_queue_fork_is_transactionally_isolated():
    scheduler = Scheduler(EngineConfig())
    scheduler.schedule(request(10))
    before = scheduler.snapshot()
    candidate = scheduler.fork()
    candidate.pop()
    candidate.schedule(request(11))
    assert scheduler.snapshot() == before
    assert candidate.snapshot() != before


def test_start_time_and_strict_timestamp():
    scheduler = Scheduler(EngineConfig(start_time_us=5))
    with pytest.raises(ValueError):
        scheduler.schedule(request(4))
    for bad in [True, 1.0, "1"]:
        with pytest.raises(ValueError):
            request(bad)


def test_seeded_permutations_match_independent_sort_oracle():
    import random
    for seed in range(20):
        rng = random.Random(seed)
        rows = [(rng.randrange(50), rng.choice(list(Phase))) for _ in range(100)]
        scheduler = Scheduler(EngineConfig(end_time_us=50))
        for time, phase in rows:
            scheduler.schedule(request(time, phase))
        expected = sorted((time, phase, seq) for seq, (time, phase) in enumerate(rows))
        actual = []
        while (item := scheduler.pop()) is not None:
            actual.append((item.due_time_us, item.phase, item.sequence))
        assert actual == expected
        assert scheduler.processed_events == 100


def test_pending_payload_cannot_mutate_shared_candidate_queue():
    from dataclasses import FrozenInstanceError
    scheduler = Scheduler(EngineConfig())
    scheduler.schedule(request(10))
    candidate = scheduler.fork()
    with pytest.raises(FrozenInstanceError):
        candidate.peek().payload.label = "corrupt"
    assert candidate.snapshot() == scheduler.snapshot()
