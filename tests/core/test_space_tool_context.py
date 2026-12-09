import asyncio
import json
from dataclasses import replace

import pytest

from quorum.core.agent_runtime import AgentInput, AgentStep, LoopingAgent
from quorum.core.models import AdapterResponse, ModelGateway
from quorum.core.spaces import SpaceItem
from quorum.core.tools import ReadSpace, ToolContext, communication_tools, read_space
from tests.core.test_agent_runtime import Answer, setup


def test_large_delivered_history_is_paged_and_loop_can_finish():
    agent = LoopingAgent(lambda view, index: AgentInput("Choose hold after inspecting the room.", "{}"),
                         "answer", lambda result, view, index: [], "test", "test")
    policy, view, context, gateway = setup(agent, tools=communication_tools(frozenset(), "unused", lambda *args: None))
    gateway.output_types["agent_step"] = AgentStep
    policy = replace(policy, output_types={"answer": Answer, "agent_step": AgentStep})
    items = tuple(SpaceItem(item_id=f"i-{i}", space_id="room", kind="answer",
                          payload=Answer(action='"' * 3500), visible_at=i) for i in range(3))
    view = replace(view, private_data=view.private_data + items)
    calls = []
    class Adapter:
        def complete(self, request, timeout):
            calls.append(request)
            return AdapterResponse(text=json.dumps(
                {"kind": "tool", "name": "read_space", "arguments_json": {"space_id": "room"}} if len(calls) == 1
                else {"kind": "final", "final_json": {"action": "hold"}}))
    gateway.adapter = Adapter()
    policy.decide(view, context)
    assert len(calls) == 2
    assert context.runtime_events[-1].payload.status == "finished"
    output = json.loads(context.runtime_events[0].payload.output_json)
    assert output["total_items"] == 3 and output["next_offset"] == 1
    assert [item["fields"]["item_id"] for item in output["items"]] == ["i-2"]
    assert len(calls[1].prompt.encode()) < 16000
    tool_context = ToolContext(view, gateway.codec)
    following = asyncio.run(read_space(ReadSpace(space_id="room", offset=1, limit=2), tool_context))
    assert [item["fields"]["item_id"] for item in following.items] == ["i-1", "i-0"]
    assert following.next_offset is None
    with pytest.raises(PermissionError):
        asyncio.run(read_space(ReadSpace(space_id="other"), tool_context))
    replay = ModelGateway(gateway.budget, gateway.codec, gateway.output_types, recorded=tuple(gateway.records))
    replay_context = replace(context, models=replay, runtime_events=[],
                             tool_replay=(context.runtime_events[0].payload,))
    policy.decide(view, replay_context)
    replay.assert_replay_consumed()
    assert replay_context.runtime_events == context.runtime_events


@pytest.mark.parametrize("arguments", [{"limit": 0}, {"limit": 21}, {"offset": -1}])
def test_invalid_page_bounds_are_rejected(arguments):
    with pytest.raises(ValueError):
        ReadSpace(space_id="room", **arguments)
