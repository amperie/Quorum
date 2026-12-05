import pytest

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import EngineConfig
from quorum.core.engine import Engine
from quorum.packs.cooperative.agents import Coordinator, Critic, Worker, schedule
from quorum.packs.cooperative.evaluation import evaluate
from quorum.packs.cooperative.protocol import STRATEGIES, Config
from quorum.packs.cooperative.scenario import register, spaces
from quorum.packs.cooperative.task import Job, Task, fixture


def build(cfg=Config(), **engine_params):
    registry = core_registry()
    register(registry)
    return Engine(EngineConfig(end_time_us=300, information_spaces=spaces(cfg), **engine_params),
        registry, "cooperative", cfg, actors=(ActorBinding("coordinator", Coordinator()),
            *(ActorBinding(w, Worker()) for w in cfg.workers),
            *((ActorBinding("critic", Critic()),) if cfg.critic else ())))


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_real_revision(strategy):
    task = fixture("revision")
    assert not evaluate(task, schedule(task, strategy)).feasible
    assert evaluate(task, schedule(task, strategy, repair=True)).feasible


@pytest.mark.parametrize("critic", [True, False])
@pytest.mark.parametrize("name", ["simple", "priorities", "revision", "infeasible"])
def test_real_engine_policies(critic, name):
    run = build(Config(fixture=name, critic=critic))
    assert run.run().status == "completed"
    assert run.state.outcome == ("unsuccessful" if name == "infeasible" else "successful")
    if name == "revision":
        assert run.state.round == 2
        assert not run.state.evaluations[0].result.feasible
        assert run.state.evaluations[-1].result.feasible


def test_distinct_strategies_and_repeatability():
    task = Task(name="distinct", jobs=(Job(job_id="A", duration=4, deadline=10),
        Job(job_id="B", duration=3, deadline=6), Job(job_id="C", duration=1)))
    assert len({schedule(task, strategy) for strategy in STRATEGIES}) == 3
    first, second = build(), build()
    assert first.run().final_hash == second.run().final_hash
