import threading
from dataclasses import replace

import pytest

from quorum.core.config import ModelBudget
from quorum.core.models import AdapterResponse, RecordingError, ReplayError
from tests.core.test_models import gateway, request


def requests(count):
    return tuple(replace(request(), key=replace(request().key, actor_id=f"agent{i}")) for i in range(count))


def budget(**updates):
    return ModelBudget(**{"max_calls": 20, "max_tokens": 400, "max_concurrency": 2, **updates})


def test_requests_overlap_but_records_keep_input_order():
    barrier = threading.Barrier(2, timeout=3)
    class Adapter:
        def complete(self, request, timeout_seconds):
            barrier.wait()
            return AdapterResponse(text='{"quantity":2}')
    live = gateway(adapter=Adapter(), budget=budget())
    expected = live.complete_batch(requests(4))
    assert all(r.status == "success" for r in expected)
    assert [r.request for r in live.records] == [live.json_request(r) for r in requests(4)]
    replay = gateway(budget=budget(), recorded=tuple(live.records))
    assert replay.complete_batch(requests(4)) == expected
    replay.assert_replay_consumed()


def test_budget_is_reserved_before_dispatch_and_refunds_wait_for_next_wave():
    live = gateway(AdapterResponse(text='{"quantity":2}', input_tokens=1, output_tokens=1), budget=budget(max_tokens=20))
    result = live.complete_batch(requests(3))
    assert [r.status for r in result] == ["success", "budget_exhausted", "budget_exhausted"]
    # The next wave may use refunded tokens, but a full reservation still must fit.
    assert live.calls == 1 and live.tokens == 2
    replay = gateway(budget=budget(max_tokens=20), recorded=tuple(live.records))
    assert replay.complete_batch(requests(3)) == result


def test_recording_failure_accounts_for_all_inflight_work():
    live = gateway(budget=budget())
    live.record_sink = lambda _: (_ for _ in ()).throw(OSError("disk full"))
    with pytest.raises(RecordingError):
        live.complete_batch(requests(2))
    assert live.calls == 2 and live.tokens == 40
    with pytest.raises(RecordingError):
        live.complete_batch(requests(1))


def test_denied_requests_do_not_accrue_provider_wait():
    live = gateway(budget=budget(max_calls=0))
    assert all(r.status == "budget_exhausted" for r in live.complete_batch(requests(3)))
    assert live.provider_wait_seconds == 0 and live.calls == 0


def test_retry_denied_by_later_reservations_does_not_sleep(monkeypatch):
    from quorum.core.model_errors import ProviderFailure
    class Adapter:
        def complete(self, request, timeout_seconds):
            if request.key.actor_id == "agent0":
                raise ProviderFailure("server_error", True)
            return AdapterResponse(text='{"quantity":2}')
    live = gateway(adapter=Adapter(), budget=budget(max_calls=3, max_retries=1))
    monkeypatch.setattr("quorum.core.model_concurrency.time.sleep", lambda _: pytest.fail("Denied retry must not wait"))
    results = live.complete_batch(requests(3))
    assert results[0].status == "budget_exhausted"
    assert live.calls == 3 and live.retry_wait_seconds == 0


def test_timeout_never_replaces_a_still_running_request_with_new_work():
    release = threading.Event()
    started = []
    class Adapter:
        def complete(self, request, timeout_seconds):
            started.append(request.key.actor_id)
            release.wait(5)
            return AdapterResponse(text='{"quantity":2}')
    live = gateway(adapter=Adapter(), budget=budget(timeout_seconds=1, stop_on_error=True))
    try:
        result = live.complete_batch(requests(4))
        assert [r.status for r in result] == ["timeout", "timeout", "budget_exhausted", "budget_exhausted"]
        assert len(started) == 2
        replay = gateway(budget=budget(timeout_seconds=1, stop_on_error=True), recorded=tuple(live.records))
        assert replay.complete_batch(requests(4)) == result
    finally:
        release.set()


def test_replay_rejects_changed_admission_or_request():
    live = gateway(budget=budget(max_calls=1))
    live.complete_batch(requests(2))
    replay = gateway(budget=budget(max_calls=2), recorded=tuple(live.records))
    with pytest.raises(ReplayError):
        replay.complete_batch(requests(2))


def test_retries_are_recorded_in_deterministic_waves():
    from quorum.core.model_errors import ProviderFailure
    class Adapter:
        def complete(self, request, timeout_seconds):
            if request.key.attempt == 1:
                raise ProviderFailure("server_error", True)
            return AdapterResponse(text='{"quantity":2}')
    config = budget(max_retries=1, retry_base_seconds=0.0, retry_max_seconds=0.0)
    live = gateway(adapter=Adapter(), budget=config)
    results = live.complete_batch(requests(2))
    assert [r.status for r in results] == ["success", "success"]
    assert [(r.request.key.actor_id, r.request.key.attempt) for r in live.records] == [
        ("agent0", 1), ("agent1", 1), ("agent0", 2), ("agent1", 2)]
    replay = gateway(budget=config, recorded=tuple(live.records))
    assert replay.complete_batch(requests(2)) == results


def test_stop_on_error_finishes_admitted_wave_but_prevents_later_dispatch():
    class Adapter:
        def complete(self, request, timeout_seconds):
            return AdapterResponse(text="invalid" if request.key.actor_id == "agent0" else '{"quantity":2}')
    live = gateway(adapter=Adapter(), budget=budget(stop_on_error=True))
    results = live.complete_batch(requests(4))
    assert [r.status for r in results] == ["schema_error", "success", "budget_exhausted", "budget_exhausted"]
    assert live.calls == 2
    replay = gateway(budget=budget(stop_on_error=True), recorded=tuple(live.records))
    assert replay.complete_batch(requests(4)) == results


def test_response_completion_order_does_not_change_recording_order():
    later_completed = threading.Event()
    main_thread = threading.get_ident()
    recorded = []
    class Adapter:
        def complete(self, request, timeout_seconds):
            if request.key.actor_id == "agent0":
                assert later_completed.wait(3)
            else:
                later_completed.set()
            return AdapterResponse(text='{"quantity":2}')
    live = gateway(adapter=Adapter(), budget=budget())
    live.record_sink = lambda record: recorded.append((record.request.key.actor_id, threading.get_ident()))
    live.complete_batch(requests(2))
    assert recorded == [("agent0", main_thread), ("agent1", main_thread)]


@pytest.mark.parametrize("value", [0, -1, 33, True, 1.5])
def test_concurrency_setting_is_bounded(value):
    with pytest.raises(ValueError):
        budget(max_concurrency=value)
