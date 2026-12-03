from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.core.state_identity import StateIdentity
from quorum.runner import build_engine


@pytest.mark.parametrize("mode", ["canonical-v1", "merkle-v1"])
def test_state_identity_is_reproducible_and_changes_with_state(mode):
    config = load_config(Path("configs/toy.yaml"))
    config = config.model_copy(update={"engine": config.engine.model_copy(update={"state_identity": mode})})
    engine = build_engine(config)
    snapshot = engine.snapshot()
    identity = engine.state_digest(snapshot)
    assert engine.state_digest(deepcopy(snapshot)) == identity
    assert engine.state_digest(replace(snapshot, next_event_sequence=1)) != identity
    assert engine.run() == build_engine(config).run()
    if mode == "canonical-v1":
        assert engine.state_digest(snapshot) == engine.registry.codec.digest(snapshot)
    else:
        assert identity.startswith("merkle-v1:")
        fresh = StateIdentity(engine.registry.codec)
        assert engine.state_digest(engine.snapshot()) == fresh.digest(engine.snapshot())


def test_incremental_identity_reuses_shared_records_and_bounds_cache():
    engine = build_engine(load_config(Path("configs/toy.yaml")))
    identity = StateIdentity(engine.registry.codec, capacity=4)
    snapshot = engine.snapshot()
    assert identity.digest(snapshot) == StateIdentity(engine.registry.codec).digest(snapshot)
    assert len(identity.cache) <= 4
    with pytest.raises(TypeError):
        identity._hash({"mutable": []})


def test_identity_version_changes_hashes_but_not_scientific_results():
    config = load_config(Path("configs/toy.yaml"))
    canonical = build_engine(config)
    structural = build_engine(config.model_copy(update={"engine": config.engine.model_copy(update={"state_identity": "merkle-v1"})}))
    assert canonical.run().status == structural.run().status == "completed"
    assert canonical.snapshot() == structural.snapshot()
    assert canonical.events == structural.events
    assert canonical.metrics_result == structural.metrics_result
    assert canonical.commits[-1].state_hash != structural.commits[-1].state_hash


def test_default_cache_keeps_live_history_and_releases_dead_records(monkeypatch):
    import gc

    from quorum.core.agents import DecisionTick
    engine = build_engine(load_config(Path("configs/toy.yaml")))
    identity = StateIdentity(engine.registry.codec)
    history = tuple(DecisionTick(decision_index=i) for i in range(17000))
    first = identity._hash(history)
    assert len(identity.cache) == len(history)
    # Scalar encoding is only needed on cache misses, not for old live history.
    monkeypatch.setattr(identity.codec, 'encode', lambda _: pytest.fail('live record rehashed'))
    assert identity._hash(history) == first
    del history
    gc.collect()
    assert not identity.cache


def test_scalar_cache_preserves_hash_bytes_types_and_negative_zero(monkeypatch):
    from hashlib import sha256

    from quorum.core.codec import canonical_json
    from quorum.core.contracts import Phase
    engine = build_engine(load_config(Path('configs/toy.yaml')))
    identity = StateIdentity(engine.registry.codec)
    for value in (None, True, False, 0, 1, 0.0, -0.0, 1.0, 'command', Phase.ACTION):
        expected = sha256(canonical_json(['quorum.state.merkle.v1', ['scalar', engine.registry.codec.encode(value)]]).encode()).hexdigest()
        assert identity._hash(value) == expected
        assert identity._hash(value) == expected
    assert identity._hash(0.0) != identity._hash(-0.0)
    assert identity._hash(1) != identity._hash(True)
    monkeypatch.setattr(identity.codec, 'encode', lambda _: pytest.fail('cached scalar re-encoded'))
    assert identity._hash('command')


def test_scalar_cache_is_bounded_and_eviction_does_not_change_identity():
    engine = build_engine(load_config(Path('configs/toy.yaml')))
    identity = StateIdentity(engine.registry.codec)
    original = identity._hash(0)
    for number in range(65540):
        identity._hash(number)
    assert len(identity.scalars) == 65536
    assert identity._hash(0) == original
