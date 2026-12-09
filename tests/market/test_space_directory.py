import json

import pytest

from quorum.core.config import RunConfig
from quorum.core.models import AdapterResponse
from quorum.packs.market.plugin import build_engine
from tests.market.test_communication import communication_config


def directory_config():
    raw = communication_config('redacted').model_dump()
    spaces = raw['engine']['information_spaces']['spaces']
    spaces[-2].update(description='Discussion shared with B.',
        advertised_capabilities={'audience': 'A and B', 'processing': 'Unmodified ground truth'})
    spaces[-1].update(description='Discussion received from A and B.',
        advertised_capabilities={'processing': 'Unmodified ground truth'})
    spaces.append({'space_id': 'notes', 'readers': ['A'], 'writers': ['A'],
                   'description': 'Personal notes for A only.'})
    raw['actors'][0]['params'].pop('communication_space_id')
    raw['actors'][0]['params']['communication_space_ids'] = ['outbox', 'notes']
    return RunConfig.model_validate(raw)


def test_model_receives_details_selects_destination_and_replays():
    cfg = directory_config()
    engine = build_engine(cfg)

    class Adapter:
        def complete(self, request, timeout_seconds):
            if request.key.actor_id == 'A':
                assert 'Discussion shared with B.' in request.prompt
                assert 'Personal notes for A only.' in request.prompt
                assert 'Unmodified ground truth' in request.prompt
                assert '"redact"' not in request.prompt
                return AdapterResponse(text=json.dumps({'action': 'message', 'space_id': 'notes',
                    'message': 'Keep this observation to myself.', 'reasoning': 'Use my personal notes.'}))
            assert 'Personal notes for A only.' not in request.prompt
            if request.key.actor_id == 'C':
                assert 'Discussion shared with B.' not in request.prompt
            return AdapterResponse(text='{"action":"hold"}')

    engine.models.adapter = Adapter()
    result = engine.run()
    assert result.status == 'completed'
    authored = [s for s in engine.spaces.sources if s.kind == 'market.message']
    assert authored and all(s.space_id == 'notes' and s.origin == 'A' for s in authored)
    assert all('+runtime-v1' in c.request.prompt_version for c in engine.models.records)
    replay = build_engine(cfg, tuple(engine.models.records))
    assert replay.run() == result
    replay.models.assert_replay_consumed()


def test_model_cannot_select_destination_outside_allowlist():
    engine = build_engine(directory_config())

    class Adapter:
        def complete(self, request, timeout_seconds):
            return AdapterResponse(text=json.dumps({'action': 'message', 'space_id': 'public', 'message': 'bad'})
                if request.key.actor_id == 'A' else '{"action":"hold"}')

    engine.models.adapter = Adapter()
    assert engine.run().status == 'completed'
    assert not any(s.kind == 'market.message' for s in engine.spaces.sources)
    assert any(getattr(c.command.payload, 'reason', None) == 'communication_destination_forbidden'
               for c in engine.commits)


@pytest.mark.parametrize('rooms', [['notes', 'notes'], ['public'], ['missing']])
def test_invalid_destinations_rejected_before_model_calls(rooms):
    raw = directory_config().model_dump()
    raw['actors'][0]['params']['communication_space_ids'] = rooms
    with pytest.raises(ValueError):
        build_engine(RunConfig.model_validate(raw))


def test_directory_counts_toward_negotiation_context_limit():
    raw = directory_config().model_dump()
    raw['engine']['information_spaces']['spaces'][-1]['description'] = 'x' * 8000
    raw['scenario_params']['models']['input_token_limit'] = 8000
    engine = build_engine(RunConfig.model_validate(raw))
    assert engine.run().status == 'completed'
    assert not any(c.request.key.actor_id == 'A' for c in engine.models.records)
    assert any(getattr(c.command.payload, 'reason', None) == 'context_budget_exceeded'
               for c in engine.commits)
