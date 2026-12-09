# Framework agent runtime and pack authoring

## Existing runs and new scenarios

The updated UI can inspect existing runs, but their configuration and evidence
remain immutable. They do not acquire descriptions, system messages, tools, or
loop history retroactively. Create a new run to record these features; configure
`runtime: loop` explicitly when a generic loop is desired. Defaults remain
single-call. Exact replay of older recordings still requires compatible source
and runtime provenance. See [UI upgrade behavior](ui-usage.md#new-features-on-existing-runs).

The framework owns model requests, system instructions, tool validation, turn limits,
recording, and replay. A pack supplies the model profile, task prompt, authorized
observation projection, response schemas, tools, and domain action conversion.
The market pack uses this interface; other packs can adopt it without inheriting
market code. Legacy synchronous `AgentPolicy.decide` policies remain supported.

## Choose an agent

All runtime types below are in `quorum.core.agent_runtime`.

| Type | Responsibility |
| --- | --- |
| `BaseAgent` | Minimal abstract `async run_turn(turn)` interface; no prescribed reasoning strategy. |
| `AgentRuntime` | Structural protocol with the same method; subclassing is optional. |
| `ModelAgent` | One model request, a pack-supplied response converter, explicit completion. |
| `LoopingAgent` | Repeated model/tool steps until a final domain response. |
| `RuntimePolicy` | Adapts an agent to the engine's synchronous policy interface. |
| `AgentTurn` | Actor-bound observations, model calls, tools, budgets, and `finish`. |

Create a fresh agent/runtime binding per actor. Keep durable memory in recorded
scenario state and observations. Within-turn graph state and history can be local.
Unrecorded cross-turn caches, network reads, or random generators undermine replay.

## Minimal custom agent

```python
from quorum.core.agent_runtime import BaseAgent, AgentTurn

class DeliberatingAgent(BaseAgent):
    async def run_turn(self, turn: AgentTurn) -> None:
        draft = await turn.call_llm("Assess the available choices", output_type="decision")
        if draft.status != "success":
            await turn.finish()
            return
        result = await turn.call_llm(
            "Reconsider this draft: " + turn.codec.dumps(draft.output),
            output_type="decision",
        )
        actions = convert_to_proposals(result.output) if result.status == "success" else []
        await turn.finish(actions)
```

`convert_to_proposals` is pack code. Register its frozen `Record` response and
proposal schemas with the registry. An intermediate response never completes a
turn. Returning without `finish()` records `incomplete` and releases no actions.
A second finish, a call after finish, failure, cancellation, or exhausted budget
releases no actions. Calls within one turn must be awaited sequentially.

Bind it during `ScenarioPlugin.build`:

```python
from quorum.core.agent_runtime import RuntimePolicy, RuntimeLimits
from quorum.core.agents import ActorBinding
from quorum.core.model_config import ModelProfile
from quorum.core.models import ModelGateway

profile = ModelProfile(provider="fake", model="example", input_token_limit=16384)
outputs = {"decision": Decision}  # pack-owned, registered Record
models = ModelGateway(config.engine.model_budget, registry.codec, outputs,
    recorded=recorded, adapter=profile.adapter() if recorded is None else None,
    allow_live=profile.live)
policy = RuntimePolicy(DeliberatingAgent(), profile, registry.codec, outputs,
    config.run_id, tools=pack_tools, limits=RuntimeLimits(),
    allowed_actions=frozenset({"example.submit"}),
    action_descriptions=("Submit a candidate; the scenario validates feasibility.",))
binding = ActorBinding(actor_id, policy)
# Pass actors=(binding,) and models=models to Engine.
```

This is an assembly fragment: the pack defines `Decision`, `pack_tools`, config,
registry, and domain converters. Use `RoutingAdapter` for different per-actor
profiles. Replay construction must not create live adapters. Engine model budgets
default to zero; configure nonzero call/token limits explicitly.

`ModelProfile` supports the existing fake, Bedrock, OpenRouter, and HTTPS chat
adapters. Packs choose provider/model and live opt-in. Credentials stay in the
configured environment. Bedrock requires `AWS_BEARER_TOKEN_BEDROCK` and a region;
it does not fall back to profiles, SSO, or IAM-role credentials. See [Bedrock setup](bedrock.md). `MarketModelConfig` remains a
compatibility subclass with the market default model name.

## System instructions and observations

Every `turn.call_llm` creates an `AgentModelRequest` with a separate system prompt.
It includes actor identity, simulation time, decision index, permissions, action
descriptions, available tools and their schemas, and the requested response schema.
The agent's task is a user message. HTTP chat adapters send a system-role message;
Bedrock sends its separate Converse system field. Intermediate user/assistant
history is preserved in the recorded request and shown in the UI.

The framework automatically supplies the actor's information-space directory on
every call, including authored descriptions, advertised claims, and enforced
read/write access. Actual hidden routes/transformations are not included. Claims
are labeled as claims; they may deliberately disagree with scenario mechanics.
The default context contains the complete frozen actor view. `AgentInput(prompt,
observations)` lets a pack supply a compact domain projection; it cannot remove
the framework directory. Use only the actor's authorized view to build it.

No context is silently truncated. Runtime checks conservatively reserve one token
per UTF-8 byte plus overhead against `input_token_limit`; increase the limit or
supply a compact projection when necessary. Provider/model context limits still
apply. System instructions guide behavior; deterministic permissions and scenario
validation enforce allowed effects.

## Tool interface

Tool types live in `quorum.core.tools`:

```python
from pydantic import BaseModel
from quorum.core.tools import ToolPayload, ToolContext, ToolDefinition

class LookupInput(ToolPayload):
    key: str

class LookupOutput(ToolPayload):
    value: str

async def lookup(arguments: BaseModel, context: ToolContext) -> BaseModel:
    args = LookupInput.model_validate(arguments.model_dump())
    return LookupOutput(value=lookup_in_authorized_view(context.observation, args.key))

tool = ToolDefinition("lookup", "Look up a value already observed by this agent.",
    LookupInput, LookupOutput, lookup, effect="read", timeout_seconds=5)
```

`ToolPayload` forbids extra fields and coercion. `ToolDefinition` declares name,
description, input/output schemas, async handler, effect (`read`, `local`, or
`simulation`), timeout, and optional actor allowlist. Handlers receive an
authenticated actor ID through `ToolContext`, never a caller-supplied identity.
`read` and `local` return the declared Pydantic output type. `simulation` returns
a registered `Proposal`; its output schema must accept `status="proposed"` and
`action=<kind>` (use `ProposedAction`). It stages the proposal until `finish`.
It does not mutate the simulation. Tools run as trusted pack Python, not inside a
security sandbox; external irreversible side effects are not rolled back.

`await turn.call_tool(name, arguments)` returns a `ToolCallRecord` containing
status, canonical arguments/result JSON, error code, and any staged proposal.
Statuses distinguish success, proposed, denied, timeout, and execution/validation
error. Unknown tools and unauthorized actors cannot execute handlers. Tool input
and output byte limits are explicit; oversized output is rejected.

`communication_tools(allowed_spaces, message_kind, payload_factory)` supplies
`read_space` and `send_message`. Reading returns only items already delivered
in the frozen view, newest first. It defaults to one item; `limit` (1–20) and
`offset` (starting at zero) page through older items. Results include `total_items`
and `next_offset` (null at the end), so omitted history is explicit. Reading another
page still costs a tool call. Oversized individual items remain subject to the
tool byte limit. Looping agents receive parsed tool output without a second layer
of JSON-string escaping; the full tool record remains in replay evidence.
Sending validates space access and the pack allowlist, then
builds `SpaceWrite` using the authenticated actor. The payload factory supplies the
pack's message Record. Publication, transformations, delivery, and acceptance
remain separate engine events. `ModelAgent` converters may return `ToolInvocation`
alongside `Proposal` values to use these same services for single-call decisions.

## Loops and graphs

`LoopingAgent` requests `AgentStep`, which must be in both runtime and gateway
output registries under `agent_step`:

```json
{"kind":"tool","name":"read_space","arguments_json":{"space_id":"room"}}
```

```json
{"kind":"final","final_json":{"action":"hold"}}
```

This is a portable JSON tool protocol, not native provider function calling.
`arguments_json` and `final_json` accept JSON objects or legacy JSON-encoded
object strings. Objects normalize to immutable strings for storage and replay.
Tool arguments and final decisions are validated against their respective schemas
before use; nesting does not bypass permissions or domain validation.
Tool results return to the agent loop, and only the final domain response invokes
its converter. A final hold still commits any successfully staged simulation tools.
A failed or incomplete turn discards those staged proposals.

For LangGraph or another orchestrator, implement a custom `BaseAgent.run_turn`:
build a per-turn graph whose nodes await `turn.call_llm` and `turn.call_tool`, then
`await graph.ainvoke(initial_state)` and explicitly `await turn.finish(actions)`.
Do not call the provider directly from graph nodes. This keeps framework prompts,
identity, budgets, and recording intact. No LangGraph dependency or vendor-specific
graph adapter is required by Quorum; a specific external graph integration needs
its own tests. The framework waits for the custom coroutine to finish.

`RuntimeLimits` / scenario-configurable `AgentRuntimeConfig` bound steps, model
calls, tool calls, final actions, tool bytes, and turn duration. Defaults are
16 / 8 / 8 / 4 / 65536 bytes / 300 seconds. Engine model and proposal limits also
apply. Runtime model-call limits count logical calls; provider retries also consume
the gateway attempt/token budget. Async deadlines are cooperative: non-yielding Python cannot be forcibly
interrupted, and an in-flight synchronous model call is subject to the gateway's
provider deadline and executor shutdown. Use bounded async tools.

## Market configuration

Existing `policy: model` actors default to `runtime: single`. To use the generic
loop, configure the actor as follows alongside the existing market setup:

```yaml
policy: model
params:
  model_profile: negotiator
  negotiation: true
  runtime: loop
  runtime_limits:
    max_model_calls: 6
    max_tool_calls: 4
    max_steps: 10
  instruction: "Negotiate using the observations and available communication spaces."
  communication_space_ids: [outbox, notes]
```

The profile remains in `scenario_params.model_profiles`. Give looping runs enough
engine call/token budget for multiple calls per decision. The market supplies
trading rules, prompts, compact observations, and response-to-order conversion;
the framework supplies provider invocation, system prompts, loops, communication
tools, and completion. For a custom market agent, bind its `RuntimePolicy` in the
pack's plugin just as for another scenario; no arbitrary class import is accepted
from YAML. See [information spaces](information-space-descriptions.md) for authored
space descriptions and advertised claims in scenario configuration.

## Evidence and replay

Model calls retain system/user/history fields. `core.tool_call` records intermediate
outcomes and `core.agent_turn` records completion status and counts. Tool records
are committed with the decision; a process crash before that commit does not
produce a complete tool journal. Tools must not rely on external side effects for
simulation state. Normal file replay, storage replay, and checkpoint restoration
load recorded tool outcomes and skip tool handlers. For manually constructed replay
engines, set `engine.tool_replay = replay_tools(original.commits)` before running.
Changing tool call identity or arguments causes replay failure. Wall-clock-dependent
custom code or a turn interrupted before a tool outcome is recorded can fail replay;
replay fails closed instead of invoking a handler for missing evidence.

The UI shows framework instructions, user prompts, conversation history, tool
arguments/results, and turn counts. Communication tool evidence includes the
configured space description and claims. These are researcher views and are not
proof that an action executed or that an agent received a later message.

Validate custom agents with explicit-finish, failure, permission, looping,
record/replay, and UI tests. Start with `tests/core/test_agent_runtime.py`,
`tests/market/test_market_agent_runtime.py`, and `tests/test_agent_runtime_browser.py`.


### Live response compatibility

The December 8 smoke investigation reproduced Nova Micro and Nova Pro returning
nested `final_json` objects where the original runtime required escaped strings.
The shared framework now accepts both representations, including object-valued
`arguments_json`, and distinguishes the outer step schema from the pack's final
decision instructions. The captured response shapes are regression fixtures.
Eight capped post-fix live requests passed across all configured negotiation and
stronger-smoke profiles, with retries disabled: seven final decisions and one tool
request. These checks establish initial-response compatibility, not multi-round
trading quality or guaranteed provider availability. Progress logs now identify
the actor, model and provider diagnostic code without printing prompts/responses.

Validation: 40 runtime/regression tests and 32 browser/progress tests passed;
mypy and Ruff passed. Legacy string recordings, including invalid response evidence,
remain decodable. Invalid final actions still fail without executing proposals.
