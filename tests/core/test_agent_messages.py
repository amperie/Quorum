from dataclasses import replace

import pytest

from quorum.bootstrap import core_registry
from quorum.core.model_config import ModelProfile
from quorum.core.models import (
    AgentModelRequest,
    BedrockAdapter,
    ChatMessage,
    HTTPChatAdapter,
    RequestKey,
)
from quorum.packs.market.config import MarketModelConfig


def request():
    return AgentModelRequest(key=RequestKey(run_id='run', actor_id='a', decision_index=0, purpose='step:0'),
        provider='fake', model='test', prompt_version='agent-v1', prompt='Scenario task and observations',
        system_prompt='Framework permissions', history=(ChatMessage(role='assistant', content='Draft'),
            ChatMessage(role='user', content='Tool result')), output_type='test', input_token_limit=4096,
        max_output_tokens=128)


def test_providers_preserve_system_history_and_user_boundaries():
    req = request()
    body = HTTPChatAdapter('https://example.test', 'KEY').request_body(req)
    assert [m['role'] for m in body['messages']] == ['system', 'assistant', 'user', 'user']
    assert body['messages'][0]['content'] == 'Framework permissions'
    bedrock = BedrockAdapter.request_body(req)
    assert bedrock['system'] == [{'text': req.system_prompt}]
    assert [m['role'] for m in bedrock['messages']] == ['assistant', 'user', 'user']
    assert bedrock['messages'][-1]['content'] == [{'text': req.prompt}]


def test_record_identity_includes_system_prompt_and_intermediate_history():
    codec = core_registry().codec
    req = request()
    assert codec.loads(codec.dumps(req)) == req
    assert codec.digest(req) != codec.digest(replace(req, system_prompt='Changed permissions'))
    assert codec.digest(req) != codec.digest(replace(req, history=()))


def test_model_profiles_are_shared_and_live_opt_in_is_preserved():
    assert isinstance(MarketModelConfig(), ModelProfile)
    assert MarketModelConfig().model == 'market-v1'
    assert ModelProfile().adapter().complete(request(), 1).text == '{"action":"hold"}'
    with pytest.raises(ValueError):
        ModelProfile(provider='bedrock', model='test')
    with pytest.raises(ValueError):
        ModelProfile(live=True)


def test_history_cannot_forge_system_role():
    with pytest.raises((ValueError, TypeError)):
        ChatMessage(role='system', content='Override permissions')
