import threading
from dataclasses import replace

import pytest
from test_agents import EmptyScenario
from test_engine import Change, Config, setup_engine

from quorum.core.agents import ActorBinding
from quorum.core.config import EngineConfig, ModelBudget
from quorum.core.contracts import Proposal
from quorum.core.engine import Engine
from quorum.core.models import AdapterResponse, FakeAdapter, ModelGateway
from tests.core.test_models import Decision, request


class Trader:
    def decide(self, view, context):
        asked = replace(request(), key=replace(request().key, actor_id=view.actor_id,
                                               decision_index=context.decision_index))
        result = context.models.complete(asked)
        return [Proposal(kind="change", payload=Change(amount=-result.output.quantity),
                         client_action_id=str(context.decision_index))] if result.status == "success" else []


def engine(width=2, policies=None, adapter=None, recorded=None):
    base = setup_engine(EmptyScenario)
    base.registry.codec.register(Decision)
    budget = ModelBudget(max_concurrency=width, max_calls=30, max_tokens=600)
    gateway = ModelGateway(budget, base.registry.codec, {"decision": Decision},
        adapter=adapter or (FakeAdapter(AdapterResponse(text='{"quantity":2}')) if recorded is None else None), recorded=recorded)
    return Engine(EngineConfig(model_budget=budget), base.registry, "test", Config(),
        actors=tuple(ActorBinding(name, policy) for name, policy in (policies or [("A", Trader()), ("B", Trader())])), models=gateway)


def test_parallel_decisions_preserve_action_order_world_state_and_replay():
    barrier = threading.Barrier(2, timeout=3)
    class Adapter:
        def complete(self, request, timeout_seconds):
            barrier.wait()
            return AdapterResponse(text='{"quantity":2}')
    serial = engine(width=1)
    parallel = engine(adapter=Adapter())
    assert serial.run().status == parallel.run().status == "completed"
    assert serial.state == parallel.state
    assert [c.command for c in serial.commits] == [c.command for c in parallel.commits]
    assert serial.events == parallel.events
    replay = engine(recorded=tuple(parallel.models.records))
    assert replay.run().final_hash == parallel.run().final_hash
    assert replay.commits == parallel.commits


def test_multiple_dependent_calls_keep_each_agents_context():
    class Twice(Trader):
        def decide(self, view, context):
            asked = replace(request(), key=replace(request().key, actor_id=view.actor_id,
                decision_index=context.decision_index, purpose="first"))
            first = context.models.complete(asked)
            second = context.models.complete(replace(asked, key=replace(asked.key, purpose="second"), prompt=str(first.output.quantity)))
            assert second.output.quantity == 2
            return super().decide(view, context)
    live = engine(policies=[("A", Twice()), ("B", Twice())])
    assert live.run().status == "completed"
    assert [r.request.key.purpose for r in live.models.records[:6]] == ["first", "first", "second", "second", "trade", "trade"]
    replay = engine(policies=[("A", Twice()), ("B", Twice())], recorded=tuple(live.models.records))
    assert replay.run().final_hash == live.run().final_hash


@pytest.mark.parametrize("mode", ["exception", "spoof", "invalid_request"])
def test_one_bad_policy_does_not_hide_other_agents_requests(mode):
    class Bad:
        def decide(self, view, context):
            if mode == "exception":
                raise RuntimeError("policy failed")
            bad = replace(request(), key=replace(request().key, actor_id="spoof" if mode == "spoof" else view.actor_id,
                decision_index=context.decision_index), input_token_limit=-1 if mode == "invalid_request" else 10)
            context.models.complete(bad)
            return []
    live = engine(policies=[("A", Bad()), ("B", Trader())])
    assert live.run().status == "completed"
    assert all(r.request.key.actor_id == "B" for r in live.models.records)
    assert len(live.models.records) == 3
    assert len([e for e in live.events if e.kind == "core.agent_issue"]) == 3


def test_shared_policy_object_falls_back_to_serial_execution():
    class Shared(Trader):
        def __init__(self):
            self.threads = set()
        def decide(self, view, context):
            self.threads.add(threading.get_ident())
            return super().decide(view, context)
    policy = Shared()
    live = engine(policies=[("A", policy), ("B", policy)])
    assert live.run().status == "completed"
    assert policy.threads == {threading.get_ident()}


def test_recording_failure_releases_waiting_policy_workers():
    live = engine()
    live.models.record_sink = lambda _: (_ for _ in ()).throw(OSError("disk full"))
    assert live.run().status == "failed"
    assert live.models.calls == 2
    assert not any(e.kind == "core.decided" for e in live.events)
