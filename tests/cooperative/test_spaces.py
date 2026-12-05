from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import EngineConfig
from quorum.core.engine import Engine
from quorum.core.spaces import SpaceItem
from quorum.packs.cooperative.protocol import Config
from quorum.packs.cooperative.scenario import register, spaces
from quorum.packs.cooperative.task import Task


class Idle:
    def decide(self, view, context):
        return []


def engine():
    cfg = Config()
    registry = core_registry()
    register(registry)
    return Engine(EngineConfig(information_spaces=spaces(cfg)), registry, "cooperative", cfg,
        actors=tuple(ActorBinding(a, Idle()) for a in ("coordinator", "critic", *cfg.workers)))


def test_topology_denies_raw_writes_and_isolates_workers():
    topology = spaces(Config()).topology()
    for space in topology.spaces:
        assert topology.can_write(space.space_id, None)
        for actor in ("coordinator", "critic", "earliest", "shortest", "critical"):
            assert not topology.can_write(space.space_id, actor)
    assert topology.space("worker_earliest").readers == {"coordinator", "earliest"}
    assert topology.space("evaluation").readers == {"coordinator"}


def test_real_engine_bootstrap_and_codec():
    run = engine()
    assert run.run().status == "completed"
    assert run.spaces.sources
    assert any(isinstance(s.payload, Task) for s in run.spaces.sources)
    snapshot = run.snapshot()
    assert run.registry.codec.loads(run.registry.codec.dumps(snapshot)) == snapshot
    for projection in run.spaces.projections:
        assert isinstance(projection.item, SpaceItem)
