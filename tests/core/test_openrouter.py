import io
import json
from pathlib import Path

import pytest
import yaml

from quorum.core.model_errors import ProviderFailure
from quorum.core.models import ModelRequest, OpenRouterAdapter, RequestKey
from quorum.experiments.e1.live import LiveStudy
from quorum.packs.market.config import MarketModelConfig


def recipe():
    return yaml.safe_load(Path("configs/e1/e1_openrouter.yaml").read_text())


def test_openrouter_transport_routing_and_reasoning_usage(monkeypatch):
    adapter = LiveStudy.model_validate(recipe()).model.adapter()
    assert isinstance(adapter, OpenRouterAdapter)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    response = {"provider": "Groq", "model": "openai/gpt-oss-20b",
                "choices": [{"message": {"content": '{"action":"hold"}'}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 120,
                          "completion_tokens_details": {"reasoning_tokens": 100}}}

    class Opener:
        def open(self, req, timeout):
            assert req.full_url == OpenRouterAdapter.ENDPOINT
            assert req.get_header("Authorization") == "Bearer test-key"
            assert timeout == 60
            body = json.loads(req.data)
            assert body["provider"] == {"only": ["groq"], "allow_fallbacks": False,
                "require_parameters": True, "max_price": {"prompt": 0.15, "completion": 0.6}}
            assert body["reasoning"] == {"effort": "low"}
            assert body["max_tokens"] == 2048
            assert body["response_format"] == {"type": "json_object"}
            return io.BytesIO(json.dumps(response).encode())

    monkeypatch.setattr("urllib.request.build_opener", lambda *args: Opener())
    request = ModelRequest(key=RequestKey(run_id="r", actor_id="a", decision_index=0,
        purpose="trade"), provider="openrouter", model="openai/gpt-oss-20b",
        prompt_version="v1", prompt="Return JSON", output_type="e1_trade",
        input_token_limit=8192, max_output_tokens=2048)
    result = adapter.complete(request, 60)
    assert (result.input_tokens, result.output_tokens) == (30, 120)
    response["provider"] = "Another provider"
    with pytest.raises(ProviderFailure, match="unexpected_hosting_provider"):
        adapter.complete(request, 60)


@pytest.mark.parametrize("change", [{"live": False}, {"openrouter": None},
    {"endpoint": "https://example.com"}, {"aws_region": "us-west-2"},
    {"provider": "fake"}])
def test_openrouter_requires_explicit_isolated_configuration(change):
    with pytest.raises(ValueError):
        MarketModelConfig.model_validate(recipe()["model"] | change)


def test_openrouter_routing_price_cannot_exceed_study_ceiling():
    data = recipe()
    data["model"]["openrouter"]["output_usd_per_million"] = 1
    with pytest.raises(ValueError):
        LiveStudy.model_validate(data)
