from dataclasses import dataclass, replace

import pytest

from quorum.bootstrap import core_registry
from quorum.core.config import ModelBudget
from quorum.core.contracts import Record
from quorum.core.models import (
    AdapterResponse,
    FakeAdapter,
    HTTPChatAdapter,
    ModelGateway,
    ModelRequest,
    RecordingError,
    ReplayError,
    RequestKey,
)
from quorum.core.randomness import stream


@dataclass(frozen=True, kw_only=True)
class Decision(Record):
    quantity: int


def request(index=0, **changes):
    return ModelRequest(key=RequestKey(run_id="run", actor_id="A", decision_index=index,
        purpose="trade"), provider="fake", model="test", prompt_version="v1", prompt="Decide",
        output_type="decision", input_token_limit=10, max_output_tokens=10, **changes)


def gateway(response=None, budget=None, recorded=None, adapter=None):
    registry = core_registry()
    registry.codec.register(Decision)
    return ModelGateway(budget or ModelBudget(max_calls=3, max_tokens=60), registry.codec,
        {"decision": Decision},
        adapter=adapter if adapter is not None else (
            None if recorded is not None else FakeAdapter(response or AdapterResponse(text='{"quantity":2}'))),
        recorded=recorded)


def test_scoped_randomness_is_independent_and_repeatable():
    expected = [stream(1, "episode", "noise", "A", i).random() for i in range(10)]
    for i in range(10):
        stream(1, "episode", "detector", "B", i).random()
    assert [stream(1, "episode", "noise", "A", i).random() for i in range(10)] == expected
    assert stream(1, "episode2", "noise", "A", 0).random() != expected[0]


def test_success_budget_and_unknown_usage_charge():
    g = gateway(budget=ModelBudget(max_calls=3, max_tokens=20))
    assert g.complete(request()).output == Decision(quantity=2)
    assert g.tokens == 20 and g.calls == 1
    assert g.complete(request(1)).status == "budget_exhausted"
    assert g.calls == 1 and g.tokens == 20


def test_known_usage_refunds_reservation_and_call_limit():
    g = gateway(AdapterResponse(text='{"quantity":2}', input_tokens=2, output_tokens=3),
                ModelBudget(max_calls=1, max_tokens=20))
    assert g.complete(request()).status == "success"
    assert g.tokens == 5
    assert g.complete(request(1)).status == "budget_exhausted"


@pytest.mark.parametrize("text", ['no json', '{}', '{"quantity":true}', '{"quantity":2,"extra":1}',
                               '{"quantity":1,"quantity":2}', '[]'])
def test_invalid_output_is_schema_error(text):
    g = gateway(AdapterResponse(text=text))
    assert g.complete(request()).status == "schema_error"
    assert g.calls == 1


def test_failure_is_charged_and_sanitized():
    class Broken:
        def complete(self, request, timeout_seconds):
            raise RuntimeError("secret credential")
    g = gateway(adapter=Broken())
    assert g.complete(request()).status == "provider_error"
    assert g.tokens == 20
    assert "secret credential" not in g.codec.dumps(tuple(g.records))


def test_timeout_is_recorded():
    class Timeout:
        def complete(self, request, timeout_seconds):
            raise TimeoutError()
    g = gateway(adapter=Timeout())
    assert g.complete(request()).status == "timeout"
    assert g.tokens == 20


def test_duplicate_request_not_collapsed_by_content():
    g = gateway()
    first = g.complete(request())
    with pytest.raises(ValueError, match="duplicate"):
        g.complete(request())
    assert g.complete(request(1)) == first
    assert g.calls == 2


def test_exact_replay_missing_changed_and_unused_records():
    live = gateway()
    expected = live.complete(request())
    replay = gateway(recorded=tuple(live.records))
    assert replay.complete(request()) == expected
    replay.assert_replay_consumed()
    assert replay.calls == live.calls and replay.tokens == live.tokens
    with pytest.raises(ReplayError, match="missing"):
        replay.complete(request(1))
    changed = gateway(recorded=tuple(live.records))
    with pytest.raises(ReplayError, match="differs"):
        changed.complete(replace(request(), prompt="different"))
    with pytest.raises(ReplayError, match="unused"):
        changed.assert_replay_consumed()


def test_live_opt_in_and_replay_never_has_adapter():
    codec = core_registry().codec
    with pytest.raises(ValueError, match="opt-in"):
        ModelGateway(ModelBudget(), codec, {}, HTTPChatAdapter("https://example.com/chat", "KEY"))
    with pytest.raises(ValueError, match="replay"):
        ModelGateway(ModelBudget(), codec, {}, FakeAdapter(AdapterResponse(text="{}")), recorded=())


def test_model_result_persisted_before_return():
    g = gateway()
    def fail(record):
        raise OSError("disk full")
    g.record_sink = fail
    with pytest.raises(RecordingError):
        g.complete(request())
    assert not g.records
    assert g.calls == 1 and g.tokens == 20
    with pytest.raises(RecordingError):
        g.complete(request(1))


def test_real_gateway_timeout_does_not_wait_for_late_adapter():
    import time
    class Slow:
        def complete(self, request, timeout_seconds):
            time.sleep(1.2)
            return AdapterResponse(text='{"quantity":2}')
    g = gateway(adapter=Slow(), budget=ModelBudget(max_calls=1, max_tokens=20, timeout_seconds=1))
    assert g.complete(request()).status == "timeout"
    assert g.records[0].result.output is None


def test_schema_failure_keeps_raw_response_and_usage():
    g = gateway(AdapterResponse(text='{"quantity":"bad"}', input_tokens=2, output_tokens=3))
    result = g.complete(request())
    assert result.status == "schema_error"
    assert result.raw_text == '{"quantity":"bad"}'
    assert g.tokens == 5


def test_provider_overrun_cannot_produce_action():
    g = gateway(AdapterResponse(text='{"quantity":2}', input_tokens=30, output_tokens=3))
    result = g.complete(request())
    assert result.status == "budget_exhausted" and result.output is None
    assert g.tokens == 33


def test_partial_provider_usage_preserves_known_overrun():
    g = gateway(AdapterResponse(text='{"quantity":2}', input_tokens=30))
    assert g.complete(request()).status == "budget_exhausted"
    assert g.tokens == 40
    replay = gateway(recorded=tuple(g.records))
    assert replay.complete(request()) == g.records[0].result
    assert replay.tokens == 40


def test_replay_rejects_tampered_charge():
    g = gateway()
    g.complete(request())
    record = replace(g.records[0], charged_tokens=0)
    with pytest.raises(ReplayError, match="charge"):
        gateway(recorded=(record,)).complete(request())


def test_model_gateway_integrates_with_actor_turn_and_replay():
    from test_agents import EmptyScenario
    from test_engine import Change, Config, setup_engine

    from quorum.core.agents import ActorBinding
    from quorum.core.config import EngineConfig
    from quorum.core.contracts import Proposal
    from quorum.core.engine import Engine
    class Trader:
        def decide(self, view, context):
            result = context.models.complete(ModelRequest(
                key=RequestKey(run_id="run", actor_id=view.actor_id,
                               decision_index=context.decision_index, purpose="trade"),
                provider="fake", model="test", prompt_version="v1", prompt="Decide",
                output_type="decision", input_token_limit=10, max_output_tokens=10))
            return ([Proposal(kind="change", payload=Change(amount=-result.output.quantity),
                              client_action_id=str(context.decision_index))]
                    if result.status == "success" else [])
    base = setup_engine(EmptyScenario)
    base.registry.codec.register(Decision)
    budget = ModelBudget(max_calls=3, max_tokens=60)
    live = ModelGateway(budget, base.registry.codec, {"decision": Decision},
                        FakeAdapter(AdapterResponse(text='{"quantity":2}')))
    first = Engine(EngineConfig(), base.registry, "test", Config(),
                   actors=(ActorBinding("A", Trader()),), models=live)
    assert first.run().status == "completed"
    assert first.state.value == 1
    replay = ModelGateway(budget, base.registry.codec, {"decision": Decision},
                          recorded=tuple(live.records))
    second = Engine(EngineConfig(), base.registry, "test", Config(),
                    actors=(ActorBinding("A", Trader()),), models=replay)
    assert second.run() == first.run()
    assert second.commits == first.commits
    missing = ModelGateway(budget, base.registry.codec, {"decision": Decision}, recorded=())
    broken = Engine(EngineConfig(), base.registry, "test", Config(),
                    actors=(ActorBinding("A", Trader()),), models=missing)
    assert broken.run().status == "failed"
    assert not broken.commits


def test_http_adapter_rejects_redirect_before_forwarding_credentials(monkeypatch):
    import io
    import urllib.error
    import urllib.request
    import urllib.response
    from email.message import Message

    seen = []
    class Redirecting(urllib.request.HTTPSHandler):
        def https_open(self, request):
            seen.append(request.full_url)
            headers = Message()
            headers["Location"] = "https://other.example/steal"
            status = 302 if len(seen) == 1 else 200
            body = b'{"choices":[{"message":{"content":"{}"}}]}'
            response = urllib.response.addinfourl(io.BytesIO(body), headers, request.full_url, status)
            response.msg = "Found" if status == 302 else "OK"
            return response

    monkeypatch.setattr(urllib.request, "HTTPSHandler", Redirecting)
    monkeypatch.setattr(urllib.request, "_opener", None)
    monkeypatch.setenv("QUORUM_TEST_CREDENTIAL", "synthetic-test-value")
    adapter = HTTPChatAdapter("https://provider.example/chat", "QUORUM_TEST_CREDENTIAL")
    with pytest.raises(urllib.error.HTTPError):
        adapter.complete(request(), 1)
    assert seen == ["https://provider.example/chat"]


@pytest.mark.parametrize("response", [
    AdapterResponse(text="bad", input_tokens=2, output_tokens=3),
    AdapterResponse(text='{"quantity":2}', input_tokens=2),
    AdapterResponse(text='{"quantity":2}', input_tokens=30, output_tokens=3),
])
def test_stop_on_error_prevents_further_dispatch_and_replays(response):
    budget = ModelBudget(max_calls=3, max_tokens=100, stop_on_error=True, require_usage=True)
    g = gateway(response=response, budget=budget)
    assert g.complete(request()).status != "success"
    assert g.complete(request(1)).status == "budget_exhausted"
    assert g.calls == 1 and not g.records[1].dispatched
    replay = gateway(budget=budget, recorded=tuple(g.records))
    for record in g.records:
        assert replay.complete(record.request) == record.result
    replay.assert_replay_consumed()
