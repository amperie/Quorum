import pytest

from quorum.bootstrap import core_registry
from quorum.core.config import ModelBudget
from quorum.core.model_errors import ProviderFailure
from quorum.core.model_routing import PacedAdapter
from quorum.core.models import (
    AdapterResponse,
    FakeAdapter,
    HTTPChatAdapter,
    ModelGateway,
    ModelRequest,
    RequestKey,
)


def test_pacing_shared_across_wrappers_and_honors_deadline(monkeypatch):
    from quorum.core import model_routing
    monkeypatch.setattr(model_routing, "_local_pacer", model_routing.DispatchPacer())
    clock = [100]
    monkeypatch.setattr(model_routing.time, "monotonic", lambda: clock[0])
    sleeps = []
    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds
    monkeypatch.setattr(model_routing.time, "sleep", sleep)
    fake = FakeAdapter(AdapterResponse(text='{}'))
    a, b = PacedAdapter(fake, "shared", 60), PacedAdapter(fake, "shared", 60)
    req = ModelRequest(key=RequestKey(run_id="r", actor_id="a", decision_index=0, purpose="t"),
        provider="fake", model="fake", prompt_version="v1", prompt="", output_type="t", input_token_limit=10, max_output_tokens=10)
    a.complete(req, 10)
    b.complete(req, 10)
    assert sleeps == [1]
    with pytest.raises(ProviderFailure, match="local_rate_limit"):
        b.complete(req, 2)
    assert model_routing._local_pacer.next["shared"] == 102


def test_pacing_wrapper_cannot_bypass_live_opt_in():
    adapter = PacedAdapter(HTTPChatAdapter("https://example.invalid", "KEY"), "a", 60)
    with pytest.raises(ValueError, match="opt-in"):
        ModelGateway(ModelBudget(), core_registry().codec, {}, adapter=adapter)


def test_fence_normalization_is_opt_in_and_does_not_extract_embedded_json():
    from quorum.core.models import parse_json
    fenced = '```json\n{"action":"hold"}\n```'
    assert parse_json(fenced, True) == {"action": "hold"}
    for text, allowed in [(fenced, False), ('Here is JSON: '+fenced, True),
                          ('```json\n{"a":1,"a":2}\n```', True)]:
        with pytest.raises(ValueError):
            parse_json(text, allowed)
