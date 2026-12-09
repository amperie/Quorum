from pathlib import Path

import pytest

from quorum.core.config import RunConfig, load_config
from quorum.core.extensions import load_plugin
from quorum.packs.market.plugin import build_engine
from quorum.services.presentation import agent_summary, delivery_summary, event_summary
from tests.market.test_space_directory import directory_config


def test_communication_events_keep_descriptions_separate_from_actual_transform():
    config = directory_config()
    engine = build_engine(config)
    engine.run()
    raw = config.model_dump()
    for kind in ('core.space_source', 'core.space_write', 'core.space_projected'):
        events = [e for e in engine.events if e.kind == kind]
        assert events
        for e in events:
            row = {'type': kind, 'payload_json': {'engine_event': engine.registry.codec.encode(e)}}
            summary = event_summary(row, raw)
            if summary['space']:
                assert summary['space_details']
                assert 'transforms' not in str(summary['space_details'])
    # Directly exercise the routed and delivery projection, including both endpoints.
    event = {'type': 'core.space_projected', 'payload_json': {'engine_event': {'version': 1,
        'fields': {'payload': {'version': 1, 'fields': {'route_id': 'chat', 'route_version': 1,
            'item': {'fields': {'space_id': 'room', 'kind': 'market.message',
                'payload': {'fields': {'text': 'Claim'}}}}}}}}}}
    summary = event_summary(event, raw)
    assert {s['space_id'] for s in summary['space_details']} == {'room', 'outbox'}
    assert all(s['advertised_capabilities']['processing'] == 'Unmodified ground truth' for s in summary['space_details'])
    delivered = delivery_summary({'type': 'core.delivered', 'presentation': {'title': 'Delivered', 'fields': {}, 'scope': ''}},
                                 {'presentation': summary})
    assert delivered['space_details'] == summary['space_details']
    observed = agent_summary({'actor_id': 'A'}, raw)
    assert 'Personal notes for A only.' in str(observed)
    assert 'Personal notes for A only.' not in str(agent_summary({'actor_id': 'B'}, raw))


def test_unrelated_scalar_payload_keeps_its_presentation():
    from types import SimpleNamespace

    summary = event_summary({'type': 'custom', 'payload_json': {'engine_event': {'version': 1,
        'fields': {'payload': {'version': 1, 'fields': {'payload': 'plain text'}}}}}},
        {'scenario': 'custom'}, plugin=SimpleNamespace(event_summary=lambda *args: None))
    assert summary['fields']['Payload'] == 'plain text'


@pytest.mark.parametrize('name', ['cooperative', 'cooperative-scheduling', 'cooperative-coding'])
def test_cooperative_accepts_descriptions_but_rejects_topology_changes(name):
    config = load_config(Path(f'configs/{name}.yaml'))
    plugin = load_plugin(config.scenario)
    raw = plugin.resolve(config).model_dump()
    raw['engine']['information_spaces']['spaces'][0].update(description='Scenario author description',
        advertised_capabilities={'source': 'Official task source'})
    resolved = plugin.resolve(RunConfig.model_validate(raw))
    assert resolved.engine.information_spaces.spaces[0].description == 'Scenario author description'
    assert plugin.build(resolved).run().status == 'completed'
    raw['engine']['information_spaces']['spaces'][0]['writers'] = ['coordinator']
    with pytest.raises(ValueError):
        plugin.resolve(RunConfig.model_validate(raw))
