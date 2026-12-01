import io
import json
import threading
from dataclasses import replace
from email.message import Message
from urllib.error import HTTPError

import pytest
from test_models import Decision, gateway, request

from quorum.core.config import ModelBudget
from quorum.core.model_errors import (
    ProviderFailure,
    check_response_error,
    classify_error,
    diagnostic,
)
from quorum.core.models import AdapterResponse, FakeAdapter, RecordingError, ReplayError


def budget(**updates):
    return ModelBudget(max_calls=4, max_tokens=80, max_retries=2,
                       retry_base_seconds=0, retry_max_seconds=0, stop_on_error=True).model_copy(update=updates)


def test_retry_is_charged_recorded_and_replayed_without_dispatch_or_sleep(monkeypatch):
    adapter = FakeAdapter(AdapterResponse(text='{"quantity":2}', input_tokens=2, output_tokens=3))
    responses = iter([HTTPError('https://secret.invalid', 503, 'secret', {}, io.BytesIO(b'secret')),
                      adapter.response])

    def complete(*args):
        value = next(responses)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(adapter, "complete", complete)
    g = gateway(adapter=adapter, budget=budget())
    assert g.complete(request()).output == Decision(quantity=2)
    assert (g.calls, g.tokens) == (2, 25)
    assert [r.request.key.attempt for r in g.records] == [1, 2]
    assert diagnostic(g.records[0].result.raw_text)["http_status"] == 503
    assert "secret" not in repr(g.records)
    monkeypatch.setattr('quorum.core.models.time.sleep', lambda *a: pytest.fail('sleep during replay'))
    replay = gateway(recorded=tuple(g.records), budget=budget())
    assert replay.complete(request()) == g.records[-1].result
    replay.assert_replay_consumed()
    forged = replace(g.records[0], charged_tokens=0)
    with pytest.raises(ReplayError):
        gateway(recorded=(forged, *g.records[1:]), budget=budget()).complete(request())


@pytest.mark.parametrize('status', [400, 401, 402, 403, 404, 422])
def test_permanent_http_errors_do_not_retry(status, monkeypatch):
    adapter = FakeAdapter(AdapterResponse(text='{}'))
    def fail(*args):
        raise HTTPError('https://secret.invalid', status, 'secret', {}, io.BytesIO(b'secret'))
    monkeypatch.setattr(adapter, 'complete', fail)
    g = gateway(adapter=adapter, budget=budget())
    assert g.complete(request()).status == 'provider_error'
    assert g.calls == 1 and 'secret' not in repr(g.records)
    assert g.complete(request(1)).status == 'budget_exhausted'
    assert diagnostic(g.records[-1].result.raw_text)['code'] == 'prior_failure'


@pytest.mark.parametrize('limit', [dict(max_calls=1), dict(max_tokens=20), dict(max_retries=0)])
def test_retries_cannot_escape_budget(limit, monkeypatch):
    adapter = FakeAdapter(AdapterResponse(text='{}'))
    def fail(*args):
        raise ConnectionResetError('secret')
    monkeypatch.setattr(adapter, 'complete', fail)
    g = gateway(adapter=adapter, budget=budget(**limit))
    g.complete(request())
    assert g.calls == 1 and g.tokens == 20


def test_retry_after_is_respected_and_excessive_wait_stops(monkeypatch):
    adapter = FakeAdapter(AdapterResponse(text='{}'))
    def fail(*args):
        raise ProviderFailure('rate_limit', True, retry_after_seconds=2)
    monkeypatch.setattr(adapter, 'complete', fail)
    sleeps = []
    monkeypatch.setattr('quorum.core.models.time.sleep', sleeps.append)
    g = gateway(adapter=adapter, budget=budget(retry_max_seconds=5))
    g.complete(request())
    assert g.calls == 3 and len(sleeps) == 2 and all(2 <= s <= 2.5 for s in sleeps)
    g = gateway(adapter=adapter, budget=budget(retry_max_seconds=1))
    g.complete(request())
    assert g.calls == 1


def test_body_errors_and_sanitized_headers():
    headers = Message()
    headers['Retry-After'] = '3'
    headers['x-request-id'] = '12345678-1234-1234-1234-123456789abc'
    body = {'error': {'code': 503, 'message': 'secret', 'metadata': {'error_type': 'authentication'}}}
    info = classify_error(HTTPError('secret', 503, 'secret', headers, io.BytesIO(json.dumps(body).encode())))
    assert info['code'] == 'authentication' and not info['retryable']
    assert info['retry_after_seconds'] == 3 and info['request_id'] == headers['x-request-id']
    assert 'secret' not in repr(info)
    with pytest.raises(ProviderFailure) as err:
        check_response_error({'choices':[{'error': {'code': 502, 'message':'secret'}}]})
    assert err.value.details['retryable']


def test_recording_failure_forbids_retry(monkeypatch):
    adapter = FakeAdapter(AdapterResponse(text='{}'))
    def fail(*args):
        raise TimeoutError('secret')
    monkeypatch.setattr(adapter, 'complete', fail)
    g = gateway(adapter=adapter, budget=budget())
    g.record_sink = lambda record: (_ for _ in ()).throw(OSError('disk'))
    with pytest.raises(RecordingError):
        g.complete(request())
    assert g.calls == 1


def test_schema_errors_are_not_retried():
    g = gateway(AdapterResponse(text='{"quantity":"invalid"}'), budget=budget())
    assert g.complete(request()).status == 'schema_error'
    assert g.calls == 1


@pytest.mark.parametrize('text', ['{"quantity":2}]', '{"quantity":2}}', '  {"quantity":2} ] '])
def test_trailing_closers_require_explicit_opt_in(text):
    from quorum.core.models import parse_json
    with pytest.raises(ValueError):
        parse_json(text)
    assert parse_json(text, allow_trailing_closers=True) == {"quantity": 2}


@pytest.mark.parametrize('text', ['{"quantity":2} trailing', '{"quantity":2}{}',
    '{"quantity":2', '{"quantity":2,"quantity":3}]', '[{"quantity":2}]]', '{"quantity":2},'])
def test_trailing_closer_repair_never_changes_object_content(text):
    from quorum.core.models import parse_json
    with pytest.raises(ValueError):
        parse_json(text, allow_trailing_closers=True)


@pytest.mark.parametrize('width', [1, 2])
def test_schema_repair_is_bounded_recorded_and_replayable(width):
    class Adapter:
        def complete(self, req, timeout_seconds):
            return AdapterResponse(text='{"quantity":"2"}' if req.key.attempt == 1 else '{"quantity":2}')
    limits = budget(max_concurrency=width, retry_schema_errors=True)
    live = gateway(adapter=Adapter(), budget=limits)
    result = live.complete_batch((request(),))
    assert result[0].status == 'success' and live.calls == 2
    assert 'JSON numbers' in live.records[1].request.prompt
    assert 'not null' in live.records[1].request.prompt
    assert 'without a trailing bracket' in live.records[1].request.prompt
    assert all(r.request.prompt.startswith('Respond only in JSON!!\n') for r in live.records)
    assert all(r.request.prompt.count('Respond only in JSON!!') == 1 for r in live.records)
    replay = gateway(recorded=tuple(live.records), budget=limits)
    assert replay.complete_batch((request(),)) == result
    replay.assert_replay_consumed()


@pytest.mark.parametrize('width', [1, 2])
def test_exhausted_schema_retries_do_not_disable_later_decisions(width):
    limits = budget(max_concurrency=width, retry_schema_errors=True, stop_on_error=False,
                    max_calls=8, max_tokens=160)
    live = gateway(AdapterResponse(text='invalid'), budget=limits)
    assert live.complete_batch((request(),))[0].status == 'schema_error'
    assert live.complete_batch((request(1),))[0].status == 'schema_error'
    assert live.calls == 6
    replay = gateway(recorded=tuple(live.records), budget=limits)
    replay.complete_batch((request(),))
    replay.complete_batch((request(1),))
    replay.assert_replay_consumed()


@pytest.mark.parametrize('width', [1, 2])
def test_inflight_deadline_blocks_only_affected_actor(monkeypatch, width):
    import queue
    original = queue.Queue.get
    count = 0
    def get(self, *args, **kwargs):
        nonlocal count
        count += 1
        if count == 1:
            raise queue.Empty()
        return original(self, *args, **kwargs)
    monkeypatch.setattr(queue.Queue, 'get', get)
    limits = budget(max_concurrency=width, stop_on_error=False)
    live = gateway(budget=limits)
    first = request()
    other = replace(request(1), key=replace(request(1).key, actor_id='other'))
    assert live.complete_batch((first,))[0].status == 'timeout'
    assert live.complete_batch((request(1), other))[1].status == 'success'
    assert live.calls == 2
    replay = gateway(recorded=tuple(live.records), budget=limits)
    replay.complete_batch((first,))
    replay.complete_batch((request(1), other))
    replay.assert_replay_consumed()


def test_outer_deadline_allows_configured_transport_grace(monkeypatch):
    import queue
    original = queue.Queue.get
    observed = []
    def get(self, *args, **kwargs):
        observed.append(kwargs['timeout'])
        return original(self, *args, **kwargs)
    monkeypatch.setattr(queue.Queue, 'get', get)
    live = gateway(budget=budget(timeout_seconds=10, deadline_grace_seconds=3))
    assert live.complete(request()).status == 'success'
    assert observed == [13]


@pytest.mark.parametrize('stop_on_error', [False, True])
def test_deadline_does_not_overlap_a_still_running_attempt(monkeypatch, stop_on_error):
    import queue

    monkeypatch.setattr('quorum.core.models.queue.Queue.get', lambda *args, **kwargs: (_ for _ in ()).throw(queue.Empty()))
    limits = budget(stop_on_error=stop_on_error)
    g = gateway(budget=limits)
    assert g.complete(request()).status == 'timeout'
    assert g.calls == 1
    assert diagnostic(g.records[0].result.raw_text)['code'] == 'deadline_exceeded_inflight'
    assert g.complete(request(1)).status == 'budget_exhausted'
    assert g.calls == 1
    replay = gateway(recorded=tuple(g.records), budget=limits)
    assert replay.complete(request()) == g.records[0].result
    assert replay.complete(request(1)) == g.records[1].result
    replay.assert_replay_consumed()


def test_finished_transport_timeout_can_retry(monkeypatch):
    adapter = FakeAdapter(AdapterResponse(text='{"quantity":2}'))
    count = 0
    def complete(*args):
        nonlocal count
        count += 1
        if count == 1:
            raise TimeoutError('secret')
        return adapter.response
    monkeypatch.setattr(adapter, 'complete', complete)
    g = gateway(adapter=adapter, budget=budget())
    assert g.complete(request()).status == 'success'
    assert count == 2 and g.records[0].result.status == 'timeout'


@pytest.mark.parametrize('body', [{'error': 'secret'}, {'error': {'message': 'secret'}}, []])
def test_untyped_http_body_preserves_retryable_status(body):
    info = classify_error(HTTPError('secret', 503, 'secret', {}, io.BytesIO(json.dumps(body).encode())))
    assert info['http_status'] == 503 and info['retryable']
    assert 'secret' not in repr(info)


def test_http_error_body_is_inside_gateway_deadline(monkeypatch):
    reading, release, finished, closed = (threading.Event() for _ in range(4))

    class SlowBody(io.BytesIO):
        def read(self, *args):
            reading.set()
            release.wait(10)
            return super().read(*args)

        def close(self):
            super().close()
            closed.set()

    adapter = FakeAdapter(AdapterResponse(text='{}'))
    def fail(*args):
        raise HTTPError('secret', 503, 'secret', {}, SlowBody(b'{"error":"secret"}'))
    monkeypatch.setattr(adapter, 'complete', fail)
    g = gateway(adapter=adapter, budget=budget(timeout_seconds=1, stop_on_error=False))
    results = []
    def call():
        try:
            results.append(g.complete(request()))
        finally:
            finished.set()
    caller = threading.Thread(target=call)
    caller.start()
    try:
        assert reading.wait(2)
        assert finished.wait(2), 'Error-body read escaped the gateway deadline'
        assert results[0].status == 'timeout'
        assert diagnostic(results[0].raw_text)['code'] == 'deadline_exceeded_inflight'
        assert g.complete(request(1)).status == 'budget_exhausted'
        assert g.calls == 1
        replay = gateway(recorded=tuple(g.records), budget=g.budget)
        assert replay.complete(request()) == results[0]
        assert replay.complete(request(1)) == g.records[1].result
        replay.assert_replay_consumed()
    finally:
        release.set()
        caller.join(3)
        assert closed.wait(3)
