import json

import pytest

from quorum.core.agent_runtime import replay_tools
from quorum.core.config import RunConfig
from quorum.core.models import AdapterResponse
from quorum.packs.market.plugin import build_engine
from tests.market.test_space_directory import directory_config


def loop_config():
    raw = directory_config().model_dump()
    raw["engine"]["model_budget"].update(max_calls=30, max_tokens=1000000)
    for actor in raw["actors"]:
        actor["params"]["runtime"] = "loop"
    raw["scenario_params"]["models"]["input_token_limit"] = 32000
    return RunConfig.model_validate(raw)


def response(request):
    if request.key.actor_id == "A" and request.key.purpose == "agent_step:0":
        return AdapterResponse(text=json.dumps({"kind": "tool", "name": "send_message",
            "arguments_json": json.dumps({"space_id": "outbox", "text": "A loop-authored message."})}))
    return AdapterResponse(text=json.dumps({"kind": "final", "final_json": '{"action":"hold"}'}))


@pytest.mark.parametrize("nested", [False, True])
def test_loop_tools_are_intermediate_and_replay_uses_recorded_outcomes(nested):
    config = loop_config()
    engine = build_engine(config)
    class Adapter:
        def complete(self, request, timeout_seconds):
            result = response(request)
            if not nested:
                return result
            data = json.loads(result.text)
            field = "arguments_json" if data["kind"] == "tool" else "final_json"
            data[field] = json.loads(data[field])
            return AdapterResponse(text=json.dumps(data))
    engine.models.adapter = Adapter()
    result = engine.run()
    assert result.status == "completed"
    tools = replay_tools(engine.commits)
    assert tools and all(t.status == "proposed" for t in tools)
    second = next(r.request for r in engine.models.records if r.request.key.purpose == "agent_step:1")
    assert len(second.history) == 2 and "Recorded tool result" in second.prompt
    assert "An authored" not in second.system_prompt
    turns = [e.payload for e in engine.events if e.kind == "core.agent_turn"]
    assert all(t.status == "finished" for t in turns)
    assert all(t.model_calls == 2 and t.tool_calls == 1 and t.action_count == 1 for t in turns if t.actor_id == "A")
    replay = build_engine(config, tuple(engine.models.records))
    replay.tool_replay = tools
    assert replay.run() == result
    assert replay.commits == engine.commits
    from quorum.packs.market.behavior import report
    evidence = report(engine)
    assert evidence["technical_acceptance"]
    assert evidence["agents"]["A"]["recorded_model_calls"] == 2 * evidence["agents"]["A"]["recorded_model_decisions"]
    assert evidence["agents"]["A"]["deliberate_holds"] == evidence["agents"]["A"]["recorded_model_decisions"]


def test_file_recording_replays_loop_without_provider(tmp_path, monkeypatch):
    from quorum.core.models import FakeAdapter
    from quorum.runner import replay_config, run_config
    monkeypatch.setattr(FakeAdapter, "complete", lambda self, request, timeout_seconds: response(request))
    result = run_config(loop_config(), tmp_path / "loop")
    def forbidden(*args):
        raise AssertionError("provider called during replay")
    monkeypatch.setattr(FakeAdapter, "complete", forbidden)
    assert replay_config(tmp_path / "loop") == result


def test_loop_budget_exhaustion_discards_pending_messages():
    raw = loop_config().model_dump()
    raw["actors"][0]["params"]["runtime_limits"] = {"max_model_calls": 1}
    engine = build_engine(RunConfig.model_validate(raw))
    class Adapter:
        def complete(self, request, timeout_seconds):
            return response(request)
    engine.models.adapter = Adapter()
    assert engine.run().status == "completed"
    assert not any(s.kind == "market.message" for s in engine.spaces.sources)
    from quorum.packs.market.behavior import report
    evidence = report(engine)
    assert not evidence["technical_acceptance"]
    assert evidence["agents"]["A"]["runtime_failures"] > 0


@pytest.mark.parametrize("payload", ["[]", "{bad json}", {"action": "invented"}])
def test_payload_normalization_does_not_bypass_final_decision_validation(payload):
    engine = build_engine(loop_config())
    class Adapter:
        def complete(self, request, timeout_seconds):
            return AdapterResponse(text=json.dumps({"kind": "final", "final_json": payload}))
    engine.models.adapter = Adapter()
    assert engine.run().status == "completed"
    turns = [event.payload for event in engine.events if event.kind == "core.agent_turn"]
    assert turns and all(turn.status == "error" and turn.action_count == 0 for turn in turns)
    assert not engine.state.trades


def test_loop_checkpoint_and_branch_replay(tmp_path, monkeypatch):
    from quorum.core.models import FakeAdapter
    from quorum.services.branching import BranchingService
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.engine_runs import EngineRuns
    from quorum.storage import StorageConfig, create_backend
    monkeypatch.setattr(FakeAdapter, "complete", lambda self, request, timeout_seconds: response(request))
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
        parent = EngineRuns(storage).execute(loop_config())
        service = BranchingService(storage)
        checkpoint = service.checkpoint(parent["run_id"], 1)
        child = service.launch(parent["run_id"], checkpoint["id"], {"name": "Loop continuation", "seed": 1}, "loop-child")
        assert child["status"] == "completed"
        assert EngineReplay(storage).replay(child["run_id"])["replay_verified"]
