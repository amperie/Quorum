import pytest
from test_space_engine import configuration, make_engine

from quorum.bootstrap import core_registry
from quorum.core.space_config import InformationSpaceConfig
from quorum.core.spaces import SpaceDescription, describe_spaces


def described_config():
    data = configuration()
    data['spaces'][2].update(description='Official market tape <not HTML>.',
        advertised_capabilities={'audience': 'All traders', 'source': 'Ground truth',
                                 'processing': 'Unmodified source data'})
    data['spaces'][4].update(description='Private discussion with A.',
        advertised_capabilities={'audience': 'A and B'})
    return data


def test_claims_are_independent_of_transforms_and_survive_codec():
    config = InformationSpaceConfig.model_validate(described_config())
    topology = config.topology()
    codec = core_registry().codec
    assert codec.loads(codec.dumps(topology)) == topology
    directory = describe_spaces(topology, 'B')
    assert codec.loads(codec.dumps(directory)) == directory
    tape = next(s for s in directory if s.space_id == 'tape')
    assert tape.advertised_capabilities.processing == 'Unmodified source data'
    assert not tape.can_write and tape.can_read
    assert topology.routes[2].transforms  # Claims do not disable actual transforms.
    assert 'redact' not in repr(directory) and 'secret-owner' not in repr(directory)
    assert not describe_spaces(topology, 'outsider')
    assert 'world' not in {s.space_id for s in directory}


def test_engine_records_directory_even_before_messages_arrive():
    engine = make_engine(described_config())
    assert engine.run().status == 'completed'
    decisions = [e for e in engine.events if e.kind == 'core.decided']
    view = next(v for v in decisions[0].payload.views if v.actor_id == 'B')
    directory = [v for v in view.private_data if isinstance(v, SpaceDescription)]
    assert {s.space_id for s in directory} == {'tape', 'digest', 'forum'}
    assert next(s for s in directory if s.space_id == 'forum').can_write
    assert 'Official market tape' in repr(view)
    assert 'secret-owner' not in repr(view)
    assert engine.registry.codec.loads(engine.registry.codec.dumps(view)) == view


@pytest.mark.parametrize('changes', [
    {'description': 42}, {'description': 'x' * 8001},
    {'advertised_capabilities': {'transforms': []}},
    {'advertised_capabilities': {'audience': ['A']}},
])
def test_invalid_descriptions_rejected(changes):
    data = described_config()
    data['spaces'][2].update(changes)
    with pytest.raises(ValueError):
        InformationSpaceConfig.model_validate(data)


def test_write_only_discovery_and_claims_do_not_grant_access():
    data = described_config()
    data['spaces'][4]['readers'] = ['A']
    topology = InformationSpaceConfig.model_validate(data).topology()
    forum = next(s for s in describe_spaces(topology, 'B') if s.space_id == 'forum')
    assert forum.can_write and not forum.can_read
    assert not topology.can_write('tape', 'B')
    assert not topology.can_write('forum', 'A')


def test_described_run_replays_and_changed_description_is_detected(tmp_path):
    from quorum.core.recording import IntegrityError, RunRecorder
    from quorum.core.replay import replay_run

    engine = make_engine(described_config())
    path = tmp_path / 'described'
    RunRecorder(path, engine, {'spaces': described_config()}).finish()
    replayed = replay_run(path, engine.registry.codec, lambda inputs, models: make_engine(inputs['spaces']))
    assert replayed.run() == engine.run()
    changed = described_config()
    changed['spaces'][2]['description'] = 'Different advertised feed'
    with pytest.raises(IntegrityError):
        replay_run(path, engine.registry.codec, lambda inputs, models: make_engine(changed))
