import subprocess
import sys

import pytest

from core.codec import canonical, digest
from core.contracts import EngineConfig, ScheduledRequest
from core.randomness import RandomStream, actor_order
from core.scheduler import Scheduler


def test_canonical_encoding_and_strict_config():
    assert digest({"b": {2, 1}, "a": 0}) == digest({"a": 0, "b": [1, 2]})
    for value in [float("nan"), object(), {1: "bad"}]:
        with pytest.raises(ValueError):
            canonical(value)
    for options in [{"end_time_us": 0}, {"actors": ["A", "A"]}, {"max_events": True}, {"storage": {}}, {"schema_version": 2}]:
        with pytest.raises(ValueError):
            EngineConfig(**options)


def test_scheduler_order_snapshot_and_past_rejection():
    scheduler = Scheduler()
    for time, phase in [(10, 4), (1, 3), (1, 2), (1, 3)]:
        scheduler.schedule(ScheduledRequest(due_time_us=time, phase=phase, kind="tick"))
    restored = Scheduler(scheduler.snapshot())
    assert [restored.pop().sequence for _ in range(4)] == [2, 1, 3, 0]
    with pytest.raises(ValueError):
        scheduler.schedule(ScheduledRequest(due_time_us=1, phase=2, kind="tick"), now=1, phase=3)
    snapshot = scheduler.snapshot()
    snapshot["queue"].clear()
    assert scheduler.peek() is not None


def test_scoped_randomness_and_offline_cli():
    expected = RandomStream(1, "episode", "actor", 0).randbelow(100000)
    RandomStream(1, "episode", "unrelated", 0).randbelow(100000)
    assert RandomStream(1, "episode", "actor", 0).randbelow(100000) == expected
    assert actor_order(EngineConfig(), 0) == actor_order(EngineConfig(actors=["B", "A"]), 0)
    subprocess.run([sys.executable, "-m", "quorum", "validate", "--config", "configs/toy.yaml"], check=True)


def test_scheduler_rejects_corrupt_restore_and_preserves_ties():
    scheduler = Scheduler()
    request = ScheduledRequest(due_time_us=0, phase=0, kind="tick")
    for _ in range(100):
        scheduler.schedule(request)
    snapshot = scheduler.snapshot()
    assert [Scheduler(snapshot).peek().sequence] == [0]
    assert [scheduler.pop().sequence for _ in range(100)] == list(range(100))
    snapshot["queue"].append(snapshot["queue"][0])
    with pytest.raises(ValueError):
        Scheduler(snapshot)
