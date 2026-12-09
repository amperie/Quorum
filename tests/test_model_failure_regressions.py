"""Regression coverage for the failures observed in the stopped portfolio study."""
import json
from dataclasses import replace

import pytest

from quorum.core import model_routing
from quorum.core.config import RunConfig
from quorum.core.model_errors import ProviderFailure
from quorum.core.models import AdapterResponse, FakeAdapter, ModelRequest, RequestKey
from quorum.packs.market import data
from quorum.packs.market.types import OwnOrder
from quorum.services import engine_runs
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend
from tests.market.test_portfolio_integration import config


def request():
    return ModelRequest(key=RequestKey(run_id="r", actor_id="a", decision_index=0, purpose="test"),
        provider="fake", model="test", prompt_version="test", prompt="", output_type="test",
        input_token_limit=100, max_output_tokens=100)


def test_shared_admission_and_throttle_cooldown(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(model_routing.time, "monotonic", lambda: clock[0])
    gate = model_routing.DispatchPacer()
    assert gate.acquire("haiku", 10) == 0
    assert gate.acquire("haiku", 10) == 6
    assert gate.acquire("other-model", 10) == 0
    gate.throttle("haiku", 10, 20)
    assert gate.acquire("haiku", 10) == 20
    clock[0] += 20
    assert gate.acquire("haiku", 10) == 0
    assert gate.acquire("haiku", 10) == 12  # Reduced rate shared by all workers.
    clock[0] += 301
    assert gate.acquire("haiku", 10) == 0
    assert gate.acquire("haiku", 10) == 6


def test_waiters_recheck_cooldown_and_do_not_burst(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(model_routing.time, "monotonic", lambda: clock[0])
    gate = model_routing.DispatchPacer()
    monkeypatch.setattr(model_routing, "_local_pacer", gate)
    sleeps = []
    def sleep(seconds):
        if not sleeps:
            gate.throttle("model", 60, 5)
        sleeps.append(seconds)
        clock[0] += seconds
    monkeypatch.setattr(model_routing.time, "sleep", sleep)
    adapter = model_routing.PacedAdapter(FakeAdapter(AdapterResponse(text="{}")), "model", 60)
    adapter.complete(request(), 20)
    adapter.complete(request(), 20)
    assert sleeps == [1, 4]
    assert gate.acquire("model", 60) == 2


def test_paced_adapter_propagates_sanitized_throttle_and_restores_scope(monkeypatch):
    gate = model_routing.DispatchPacer()
    class Adapter:
        def complete(self, request, timeout):
            raise ProviderFailure("ThrottlingException", retryable=True, http_status=429)
    with model_routing.pacing_scope(gate):
        adapter = model_routing.PacedAdapter(Adapter(), "haiku", 10)
    assert model_routing._shared_pacer is None
    assert adapter.pacer is gate
    with pytest.raises(ProviderFailure, match="ThrottlingException"):
        adapter.complete(request(), 120)
    assert gate.acquire("haiku", 10) > 11


def test_pacing_preserves_timeout_type_and_one_second_provider_deadline():
    class Adapter:
        def complete(self, request, timeout):
            assert timeout == 1
            raise TimeoutError("provider did not answer")
    with model_routing.pacing_scope(model_routing.DispatchPacer()):
        adapter = model_routing.PacedAdapter(Adapter(), "test", 60)
    with pytest.raises(TimeoutError):
        adapter.complete(request(), 1)


def test_limiter_failure_never_dispatches_without_admission():
    class Gate:
        def acquire(self, *args):
            raise ProviderFailure("pacing_unavailable")
    class Adapter:
        def complete(self, *args):
            pytest.fail("provider dispatched without quota admission")
    with model_routing.pacing_scope(Gate()):
        adapter = model_routing.PacedAdapter(Adapter(), "test", 60)
    with pytest.raises(ProviderFailure, match="pacing_unavailable"):
        adapter.complete(request(), 10)


@pytest.mark.parametrize("runtime", ["single", "loop"])
def test_long_order_history_and_explanation_record_and_replay(tmp_path, monkeypatch, runtime):
    engines = []
    build = engine_runs.build_engine
    def capture(*args, **kwargs):
        engine = build(*args, **kwargs)
        engines.append(engine)
        return engine
    monkeypatch.setattr(engine_runs, "build_engine", capture)
    original = data.private_snapshot
    terminal = tuple(OwnOrder(order_id=f"old-{i}", client_action_id=None, asset_id="X", side="buy",
        price=10000, remaining=0, filled_quantity=1, status="filled", order_type="limit", time_in_force="GTC")
        for i in range(1000))
    active = tuple(replace(terminal[0], order_id=status, status=status, remaining=1, filled_quantity=0)
                   for status in ("open", "pending", "dormant"))
    def history(*args, **kwargs):
        snapshot = original(*args, **kwargs)
        return replace(snapshot, orders=active + terminal)
    monkeypatch.setattr(data, "private_snapshot", history)
    raw = config(2).model_dump()
    raw["scenario_params"]["portfolio"]["events"] = []
    # Keep full source observations in the recording; only the prompt is compacted.
    raw["engine"]["max_payload_bytes"] = 1000000
    decision = {"action": "hold", "reasoning": "An explanatory summary. " * 50}
    response = {"kind": "final", "final_json": decision} if runtime == "loop" else decision
    raw["scenario_params"]["models"].update(fake_response=json.dumps(response), input_token_limit=16384,
                                            max_output_tokens=1024)
    for actor in raw["actors"]:
        actor["params"]["runtime"] = runtime
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        result = EngineRuns(store).execute(RunConfig.model_validate(raw))
        assert result["status"] == "completed", result
        calls = store.read_model_calls(result["run_id"])
        assert len(calls) == 4 and all(c["status"] == "success" for c in calls)
        engine = engines[0]
        turns = [e.payload for e in engine.events if e.kind == "core.agent_turn"]
        assert len(turns) == 4 and all(t.status == "finished" for t in turns)
        for record in engine.models.records:
            ctx = json.loads(record.request.prompt.split("Context: ", 1)[1])
            assert {o["order_id"] for o in ctx["orders"][:3]} == {"open", "pending", "dormant"}
            assert ctx["order_history"]["older_terminal_orders_omitted"] == 994
            assert len(ctx["portfolio_values"]) == 1
            assert decision["reasoning"] in record.result.raw_text
        assert EngineReplay(store).replay(result["run_id"])["final_hash"] == result["final_hash"]
