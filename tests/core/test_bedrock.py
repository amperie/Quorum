from dataclasses import replace
from unittest.mock import MagicMock, Mock

import pytest
from test_models import gateway, request

from quorum.core.models import BedrockAdapter, ModelGateway
from quorum.experiments.e1.models import Adapters
from quorum.packs.market.config import MarketModelConfig


@pytest.fixture
def aws(monkeypatch):
    boto3 = pytest.importorskip("boto3")
    session = MagicMock()
    monkeypatch.setattr(boto3, "Session", session)
    client = Mock(spec=["converse", "close"])
    session.return_value.client.return_value = client
    client.converse.return_value = {
        "output": {"message": {"content": [
            {"reasoningContent": {}}, {"text": '{"quantity":'}, {"text": '2}'},
        ]}}, "usage": {"inputTokens": 2, "outputTokens": 3},
    }
    return session, client


def test_converse_request_and_usage(aws):
    session, client = aws
    req = replace(request(), provider="bedrock", model="model-or-profile-id",
                  temperature_milli=250)
    result = BedrockAdapter("us-west-2", "research").complete(req, 7)
    session.assert_called_once_with(profile_name="research", region_name="us-west-2")
    config = session.return_value.client.call_args.kwargs["config"]
    assert config.connect_timeout == config.read_timeout == 7
    assert config.retries["total_max_attempts"] == 1
    args = client.converse.call_args.kwargs
    assert args["modelId"] == req.model
    assert args["messages"] == [{"role": "user", "content": [{"text": req.prompt}]}]
    assert args["inferenceConfig"] == {"maxTokens": 10, "temperature": 0.25}
    assert (result.text, result.input_tokens, result.output_tokens) == ('{"quantity":2}', 2, 3)
    assert result.model_version is None  # Converse does not report a resolved version.
    client.close.assert_called_once_with()


def test_budget_recording_and_offline_replay(aws):
    g = gateway()
    live = ModelGateway(g.budget, g.codec, g.output_types, BedrockAdapter(), allow_live=True)
    req = replace(request(), provider="bedrock")
    result = live.complete(req)
    assert result.status == "success" and live.tokens == 5
    replay = gateway(recorded=tuple(live.records))
    assert replay.complete(req) == result
    replay.assert_replay_consumed()
    assert aws[1].converse.call_count == 1


@pytest.mark.parametrize("timeout", [False, True])
def test_aws_failures_are_charged_and_sanitized(aws, timeout):
    from botocore.exceptions import ClientError, ReadTimeoutError

    aws[1].converse.side_effect = (
        ReadTimeoutError(endpoint_url="https://example.com") if timeout else
        ClientError({"Error": {"Code": "AccessDeniedException", "Message": "secret"}}, "Converse")
    )
    g = gateway()
    live = ModelGateway(g.budget, g.codec, g.output_types, BedrockAdapter(), allow_live=True)
    assert live.complete(request()).status == ("timeout" if timeout else "provider_error")
    assert live.tokens == 20
    assert "secret" not in live.codec.dumps(tuple(live.records))
    aws[1].close.assert_called_once_with()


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
    aws[1].converse.assert_not_called()
