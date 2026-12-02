import json
from dataclasses import replace
from io import BytesIO
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from test_models import gateway, request

from quorum.core.models import BedrockAdapter, ModelGateway, NoRedirect
from quorum.experiments.e1.models import Adapters
from quorum.packs.market.config import MarketModelConfig


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "test-secret-token")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-west-2")
    monkeypatch.setenv("AWS_PROFILE", "expired-profile")
    monkeypatch.delenv("AWS_REGION", raising=False)
    opener = Mock()
    def build(*handlers):
        assert len(handlers) == 1 and isinstance(handlers[0], NoRedirect)
        return opener
    monkeypatch.setattr("quorum.core.models.urllib.request.build_opener", build)
    payload = {
        "output": {"message": {"content": [
            {"reasoningContent": {}}, {"text": '{"quantity":'}, {"text": '2}'},
        ]}}, "usage": {"inputTokens": 2, "outputTokens": 3},
    }
    opener.open.side_effect = lambda *args, **kwargs: BytesIO(json.dumps(payload).encode())
    return opener


def test_converse_request_and_usage(aws):
    req = replace(request(), provider="bedrock", model="model/id:1",
                  temperature_milli=250)
    result = BedrockAdapter("us-west-2", "research").complete(req, 7)
    sent = aws.open.call_args.args[0]
    assert sent.full_url == "https://bedrock-runtime.us-west-2.amazonaws.com/model/model%2Fid%3A1/converse"
    assert sent.get_header("Authorization") == "Bearer test-secret-token"
    assert aws.open.call_args.kwargs == {"timeout": 7}
    args = json.loads(sent.data)
    assert args["messages"] == [{"role": "user", "content": [{"text": req.prompt}]}]
    assert args["inferenceConfig"] == {"maxTokens": 10, "temperature": 0.25}
    assert (result.text, result.input_tokens, result.output_tokens) == ('{"quantity":2}', 2, 3)
    assert result.model_version is None  # Converse does not report a resolved version.


def test_budget_recording_and_offline_replay(aws):
    g = gateway()
    live = ModelGateway(g.budget, g.codec, g.output_types, BedrockAdapter(), allow_live=True)
    req = replace(request(), provider="bedrock")
    result = live.complete(req)
    assert result.status == "success" and live.tokens == 5
    replay = gateway(recorded=tuple(live.records))
    assert replay.complete(req) == result
    replay.assert_replay_consumed()
    assert aws.open.call_count == 1
    assert "test-secret-token" not in live.codec.dumps(tuple(live.records))


@pytest.mark.parametrize("timeout", [False, True])
def test_aws_failures_are_charged_and_sanitized(aws, timeout):
    aws.open.side_effect = (
        TimeoutError("secret") if timeout else
        HTTPError("https://example.com", 403, "secret", {}, BytesIO(b"secret"))
    )
    g = gateway()
    live = ModelGateway(g.budget, g.codec, g.output_types, BedrockAdapter(), allow_live=True)
    assert live.complete(request()).status == ("timeout" if timeout else "provider_error")
    assert live.tokens == 20
    assert "secret" not in live.codec.dumps(tuple(live.records))


def test_config_routing_and_opt_in():
    config = MarketModelConfig(provider="bedrock", model="model-id", live=True,
                               aws_region="us-west-2", aws_profile="research")
    assert isinstance(config.adapter(), BedrockAdapter)
    assert isinstance(Adapters({"decision": config}).adapters["decision"], BedrockAdapter)
    with pytest.raises(ValueError, match="opt-in"):
        gateway(adapter=config.adapter())
    for changes in ({"live": False}, {"endpoint": "https://example.com"}):
        with pytest.raises(ValueError):
            MarketModelConfig(**(config.model_dump() | changes))
    with pytest.raises(ValueError):
        MarketModelConfig(aws_profile="research")


def test_invalid_temperature_does_not_dispatch(aws):
    with pytest.raises(ValueError, match="temperature"):
        BedrockAdapter().complete(request(temperature_milli=1500), 3)
    aws.open.assert_not_called()


@pytest.mark.parametrize("token", [None, "", "   "])
def test_missing_token_never_falls_back_to_profile(aws, monkeypatch, token):
    from quorum.core.model_errors import ProviderFailure
    if token is None:
        monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK")
    else:
        monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", token)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "unused-access-key")
    with pytest.raises(ProviderFailure, match="missing_credentials"):
        BedrockAdapter(profile="expired-sso").complete(request(), 3)
    aws.open.assert_not_called()


def test_invalid_region_does_not_send_token(aws):
    with pytest.raises(ValueError, match="aws_region"):
        BedrockAdapter("us-west-2.example.org/").complete(request(), 3)
    aws.open.assert_not_called()


def test_expired_token_is_authentication_failure_without_fallback(aws):
    from quorum.core.model_errors import diagnostic
    aws.open.side_effect = HTTPError("https://example.com", 401, "secret", {}, BytesIO(b"secret"))
    g = gateway()
    live = ModelGateway(g.budget, g.codec, g.output_types, BedrockAdapter(profile="expired-sso"), allow_live=True)
    result = live.complete(request())
    assert diagnostic(result.raw_text)["code"] == "authentication"
    assert diagnostic(result.raw_text)["retryable"] is False
    assert aws.open.call_count == 1
