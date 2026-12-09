import threading
import time

import pytest

from quorum.core import model_routing, model_timing
from quorum.core.model_routing import PacedAdapter
from quorum.core.models import AdapterResponse
from tests.core.test_model_concurrency import budget, requests
from tests.core.test_models import gateway, request


def test_attempt_timer_counts_active_wait_and_freezes_when_stopped(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(model_timing, "perf_counter", lambda: clock[0])
    timer = model_timing.AttemptTiming()
    timer.switch("rate_limit")
    clock[0] = 3
    assert timer.snapshot() == {"rate_limit": 3, "provider": 0}
    timer.switch("provider")
    clock[0] = 5
    timer.switch(None)
    clock[0] = 10
    assert timer.snapshot() == {"rate_limit": 3, "provider": 2}


@pytest.mark.parametrize("fails", [False, True])
def test_paced_attempts_attribute_waits_even_on_provider_failure(monkeypatch, fails):
    pacer = model_routing.DispatchPacer()
    pacer.next["test"] = time.monotonic() + .08
    monkeypatch.setattr(model_routing, "_local_pacer", pacer)
    class Adapter:
        def complete(self, request, timeout_seconds):
            time.sleep(.02)
            if fails:
                raise ValueError("provider failure")
            return AdapterResponse(text='{"quantity":2}')
    live = gateway(adapter=PacedAdapter(Adapter(), "test", 6000))
    result = live.complete(request())
    assert result.status == ("provider_error" if fails else "success")
    assert live.rate_limit_wait_seconds > .03
    assert live.provider_request_seconds >= .015
    replay = gateway(recorded=tuple(live.records))
    assert replay.complete(request()) == result
    assert replay.rate_limit_wait_seconds == replay.provider_request_seconds == 0


def test_concurrent_attempt_timers_are_isolated_and_aggregated():
    barrier = threading.Barrier(2, timeout=3)
    class Adapter:
        def complete(self, request, timeout_seconds):
            timer = model_timing.current_attempt.get()
            timer.switch("rate_limit")
            barrier.wait()
            time.sleep(.02)
            timer.switch("provider")
            time.sleep(.02)
            return AdapterResponse(text='{"quantity":2}')
    live = gateway(adapter=Adapter(), budget=budget())
    assert all(r.status == "success" for r in live.complete_batch(requests(2)))
    assert live.rate_limit_wait_seconds >= .03
    assert live.provider_request_seconds >= .03
