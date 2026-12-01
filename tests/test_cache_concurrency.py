from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from threading import Event, RLock
from types import SimpleNamespace

import pytest

from quorum.services.inspection import InspectionService
from quorum.services.overview import interpreted


@pytest.mark.parametrize("kind", ["events", "metrics"])
def test_slow_cache_miss_does_not_block_another_run(kind, monkeypatch):
    entered, release = Event(), Event()
    explorer = SimpleNamespace(storage=SimpleNamespace(get_view_runs=lambda view: None),
        context={"limits": {"max_scan_records": 100, "max_event_range": 100, "projection_cache_bytes": 1000}},
        event_cache=OrderedDict(), metric_cache=OrderedDict(),
        event_cache_lock=RLock(), metric_cache_lock=RLock())
    inspector = InspectionService(explorer)
    view = SimpleNamespace(model_dump=lambda **kwargs: {})
    calls = []
    def compute(run):
        calls.append(run)
        if run == "slow":
            entered.set()
            assert release.wait(10)
    if kind == "events":
        monkeypatch.setattr("quorum.services.projections.read_projection", lambda *args: None)
        def records(*args):
            compute(args[2])
            return iter(())
        monkeypatch.setattr("quorum.services.overview.records", records)
        def read(run):
            return list(interpreted(inspector, run, view))
    else:
        def series(run, view):
            compute(run)
            return {}
        monkeypatch.setattr(inspector, "_round_series", series)
        def read(run):
            return inspector.round_series(run, view)
    with ThreadPoolExecutor(max_workers=2) as pool:
        slow = pool.submit(read, "slow")
        try:
            assert entered.wait(3)
            assert not pool.submit(read, "fast").result(timeout=3)
            assert not slow.done()
        finally:
            release.set()
        assert not slow.result(timeout=3)
    assert not read("fast")
    assert calls.count("fast") == 1  # Empty results are valid cache hits.
