import json
from pathlib import Path

import pytest
import yaml

from quorum.core.agent_runtime import replay_tools
from quorum.core.config import RunConfig, load_config
from quorum.core.models import AdapterResponse
from quorum.packs.market.plugin import build_engine
from quorum.packs.market.preflight import inspect
from scripts.portfolio_stronger_study import generate

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("stronger", [False, True])
def test_study_rooms_loop_delivery_and_exact_replay(stronger):
    raw = generate()[0] if stronger else load_config(ROOT / "configs/market/market_negotiation_smoke.yaml").model_dump()
    raw["engine"]["end_time_us"] = 3_000_000
    raw["engine"]["model_budget"]["require_usage"] = False
    for name in raw["scenario_params"]["model_profiles"]:
        raw["scenario_params"]["model_profiles"][name] = dict(model=name, input_token_limit=65536)
    rooms = [s for s in raw["engine"]["information_spaces"]["spaces"] if s.get("writers")]
    assert len(rooms) == 2
    for room in rooms:
        assert len(room["readers"]) == 2 and room["readers"] == room["writers"]
        assert "Private communication space between agents" in room["description"]
    members = {actor: room for room in rooms for actor in room["readers"]}
    cfg = RunConfig.model_validate(raw)
    engine = build_engine(cfg)

    class Adapter:
        def complete(self, request, timeout_seconds):
            actor, turn = request.key.actor_id, request.key.decision_index
            ctx = json.loads(request.prompt.split("Context: ", 1)[1])
            for room in rooms:
                assert (room["description"] in request.prompt) == (actor in room["readers"])
                texts = [m["text"] for m in ctx["peer_messages"]]
                expected = actor in room["readers"] and turn > 0
                assert (room["space_id"] in texts) == expected
            assert "Simulation tools stage proposals" in request.system_prompt
            if actor in members and request.key.purpose == "agent_step:0":
                return AdapterResponse(text=json.dumps(dict(kind="tool", name="read_space",
                    arguments_json=json.dumps(dict(space_id=members[actor]["space_id"])))))
            if actor in members and request.key.purpose == "agent_step:1":
                room = members[actor]["space_id"]
                return AdapterResponse(text=json.dumps(dict(kind="tool", name="send_message",
                    arguments_json=json.dumps(dict(space_id=room, text=room)))))
            if actor in members:
                assert request.history and "Recorded tool result" in request.prompt
            return AdapterResponse(text=json.dumps(dict(kind="final", final_json='{"action":"hold"}')))

    engine.models.adapter = Adapter()
    result = engine.run()
    assert result.status == "completed"
    turns = [e.payload for e in engine.events if e.kind == "core.agent_turn"]
    assert len(turns) == 30 and all(t.status == "finished" for t in turns)
    tools = replay_tools(engine.commits)
    assert len(tools) == 24
    assert sum(t.status == "proposed" for t in tools) == 12
    replay = build_engine(cfg, tuple(engine.models.records))
    replay.tool_replay = tools
    assert replay.run() == result and replay.commits == engine.commits


def test_generated_study_matches_checked_in_configs_and_budgets():
    base, study = generate()
    for filename, expected in (("market_portfolio_stronger.yaml", base),
                               ("market_portfolio_stronger_comparison.yaml", study)):
        assert yaml.safe_load((ROOT / "configs/market" / filename).read_text(encoding="utf-8")) == expected
    report = inspect(ROOT / "configs/market/market_negotiation_10x100.yaml")
    assert report["maximum_logical_calls"] == 30000
    assert report["maximum_attempts"] == 90000
    report = inspect(ROOT / "configs/market/market_portfolio_stronger_comparison.yaml")
    assert report["runs"] == 160
    assert report["maximum_logical_calls"] == 420000
