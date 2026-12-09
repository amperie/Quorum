import asyncio
import random
from dataclasses import dataclass, replace

import pytest

from quorum.bootstrap import core_registry
from quorum.core.agent_runtime import BaseAgent, RuntimeLimits, RuntimePolicy
from quorum.core.agents import ActorContext
from quorum.core.config import ModelBudget
from quorum.core.contracts import AgentView, Record
from quorum.core.model_config import ModelProfile
from quorum.core.models import ModelGateway, ReplayError
from quorum.core.spaces import AdvertisedCapabilities, SpaceDescription
from quorum.core.tools import ToolDefinition, ToolPayload, communication_tools


@dataclass(frozen=True, kw_only=True)
class Answer(Record):
    action: str = "hold"


def setup(agent, **kwargs):
    registry = core_registry()
    registry.codec.register(Answer)
    profile = ModelProfile(input_token_limit=32000)
    gateway = ModelGateway(ModelBudget(max_calls=10, max_tokens=1000000), registry.codec, {"answer": Answer}, adapter=profile.adapter())
    context = ActorContext(time_us=0, decision_index=0, rng=random.Random(1), models=gateway)
    view = AgentView(actor_id="a", as_of_time_us=0, public_data=(), private_data=(
        SpaceDescription(space_id="room", description="An authored room", advertised_capabilities=AdvertisedCapabilities(), can_read=True, can_write=True),))
    policy = RuntimePolicy(agent, profile, registry.codec, {"answer": Answer}, "run", **kwargs)
    return policy, view, context, gateway


class Custom(BaseAgent):
    async def run_turn(self, turn):
        first = await turn.call_llm("Consider the room", output_type="answer")
        assert first.status == "success" and not turn.finished
        second = await turn.call_llm("Reconsider", output_type="answer")
        assert second.status == "success" and not turn.finished
        await turn.finish()


def test_custom_agent_controls_completion_and_framework_context():
    policy, view, context, gateway = setup(Custom())
    assert policy.decide(view, context) == []
    assert len(gateway.records) == 2
    assert len({r.request.key.purpose for r in gateway.records}) == 2
    assert "An authored room" in gateway.records[0].request.prompt
    assert '"actor_id":"a"' in gateway.records[0].request.system_prompt
    assert context.runtime_events[-1].payload.status == "finished"


class Empty(BaseAgent):
    async def run_turn(self, turn):
        pass


def test_returning_without_finish_is_not_completion():
    policy, view, context, _ = setup(Empty())
    policy.decide(view, context)
    assert context.runtime_events[-1].payload.status == "incomplete"


class Message(BaseAgent):
    async def run_turn(self, turn):
        result = await turn.call_tool("send_message", {"space_id": "room", "text": "hello"})
        assert result.status == "proposed" and not turn.actions
        await turn.finish()


def test_proposals_released_only_on_finish_and_replayed_without_handler():
    tools = communication_tools(frozenset({"room"}), "test.message", lambda actor, text: Answer(action=text))
    policy, view, context, _ = setup(Message(), tools=tools, allowed_actions=frozenset({"space.write"}))
    actions = policy.decide(view, context)
    assert len(actions) == 1 and actions[0].payload.space_id == "room"
    tape = tuple(e.payload for e in context.runtime_events if e.kind == "core.tool_call")
    async def forbidden(*args):
        raise AssertionError("replay must not execute")
    policy = replace(policy, tools=tuple(replace(t, handler=forbidden) for t in tools))
    replay = replace(context, runtime_events=[], tool_replay=tape)
    assert policy.decide(view, replay) == actions
    assert replay.runtime_events == context.runtime_events
    with pytest.raises(ReplayError):
        policy.decide(view, replace(context, runtime_events=[], tool_replay=()))


@pytest.mark.parametrize("failure", ["incomplete", "exception", "budget", "double_finish"])
def test_failures_discard_staged_actions(failure):
    class Failing(Message):
        async def run_turn(self, turn):
            await turn.call_tool("send_message", {"space_id": "room", "text": "hello"})
            if failure == "exception":
                raise ValueError("failed")
            if failure == "budget":
                await turn.call_llm("one", output_type="answer")
            if failure == "double_finish":
                await turn.finish()
                await turn.finish()
    tools = communication_tools(frozenset({"room"}), "test.message", lambda actor, text: Answer(action=text))
    policy, view, context, _ = setup(Failing(), tools=tools, limits=RuntimeLimits(max_steps=1),
                                    allowed_actions=frozenset({"space.write"}))
    assert policy.decide(view, context) == []
    assert context.runtime_events[-1].payload.status != "finished"


@pytest.mark.parametrize("arguments", [
    {"space_id": "private", "text": "hello"},
    {"space_id": "room", "text": "hello", "actor_id": "other"},
    {"space_id": "room", "text": 123},
])
def test_communication_permissions_and_schema(arguments):
    class Agent(BaseAgent):
        async def run_turn(self, turn):
            result = await turn.call_tool("send_message", arguments)
            assert result.status in {"denied", "error"}
            await turn.finish()
    tools = communication_tools(frozenset({"room"}), "test.message", lambda actor, text: Answer(action=text))
    policy, view, context, _ = setup(Agent(), tools=tools)
    assert policy.decide(view, context) == []


def test_tool_timeout_and_actor_visibility():
    async def slow(args, context):
        await asyncio.sleep(1)
        return ToolPayload()
    tool = ToolDefinition("slow", "Slow test", ToolPayload, ToolPayload, slow, timeout_seconds=.01)
    class Agent(BaseAgent):
        async def run_turn(self, turn):
            assert (await turn.call_tool("slow", {})).status == "timeout"
            assert (await turn.call_tool("hidden", {})).status == "denied"
            await turn.finish()
    policy, view, context, _ = setup(Agent(), tools=(tool, replace(tool, name="hidden", actors=frozenset({"b"}))))
    assert policy.decide(view, context) == []
    assert context.runtime_events[-1].payload.status == "finished"


@pytest.mark.parametrize("mode", ["timeout", "cancelled", "oversized"])
def test_turn_termination_and_effect_bounds(mode):
    class Agent(BaseAgent):
        async def run_turn(self, turn):
            if mode == "timeout":
                await asyncio.sleep(1)
            elif mode == "cancelled":
                raise asyncio.CancelledError()
            elif mode == "oversized":
                result = await turn.call_tool("send_message", {"space_id": "room", "text": "hello"})
                assert result.status == "error"
                await turn.finish()
            else:
                await turn.call_tool("send_message", {"space_id": "room", "text": "hello"})
                await turn.finish()
    tools = communication_tools(frozenset({"room"}), "test.message", lambda actor, text: Answer(action="x" * 1000))
    policy, view, context, _ = setup(Agent(), tools=tools,
        limits=RuntimeLimits(timeout_seconds=.01, max_tool_bytes=500))
    assert policy.decide(view, context) == []
    status = context.runtime_events[-1].payload.status
    assert status == {"timeout": "timeout", "cancelled": "cancelled", "action_forbidden": "finished", "oversized": "finished"}[mode]


def test_finish_rejects_unavailable_action():
    class Agent(Message):
        pass
    tools = communication_tools(frozenset({"room"}), "test.message", lambda actor, text: Answer(action=text))
    policy, view, context, _ = setup(Agent(), tools=tools)
    assert policy.decide(view, context) == []
    assert context.runtime_events[-1].payload.status == "error"
