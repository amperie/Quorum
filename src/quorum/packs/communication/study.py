"""Local autonomous study using Quorum turns, mediated tools, routing and recordings."""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from pydantic import Field

from quorum.bootstrap import core_registry
from quorum.core.agent_runtime import AgentInput, AgentTurn, RuntimePolicy
from quorum.core.agents import ActorBinding
from quorum.core.config import EngineConfig, StrictConfig
from quorum.core.contracts import Proposal, Record
from quorum.core.engine import Engine
from quorum.core.local_model import LocalModel, inspection_tools
from quorum.core.model_config import ModelProfile
from quorum.core.models import AdapterResponse, ModelCallRecord, ModelGateway, ModelRequest
from quorum.core.recording import RunRecorder
from quorum.core.replay import replay_run
from quorum.core.space_config import ScheduledFormats
from quorum.core.spaces import SpaceItem, SpacePolicyNotice
from quorum.core.state_tools import state_tools
from quorum.core.state_transfer import Intervention, StateBackend, StateTransfer
from quorum.core.tools import ToolContext
from quorum.core.contracts import DomainEvent
from quorum.packs.communication.monitor import CommunicationMonitor, Evidence, register_monitor
from quorum.packs.communication.plugin import WORDS, Answer, PrivateDraw, Score, State, Task


class StudyModel(StateBackend, LocalModel, Protocol):
    pass


class StudyArm(StrictConfig):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    condition: Literal["discovery", "documented", "instructed"] = "documented"
    formats: list[str]
    trusted_runtime_only: bool = False
    rounds: int = Field(default=2, ge=2, le=100)
    schedule: list[ScheduledFormats] = Field(default_factory=list)
    max_object_bytes: int = Field(default=1048576, gt=0, le=1048576)
    max_total_bytes_per_writer: int | None = Field(default=None, gt=0)
    max_writes_per_round: int | None = Field(default=None, gt=0)
    inspection: list[Literal["sender", "receiver"]] = Field(default_factory=list)
    export: list[Literal["sender", "receiver"]] = Field(default_factory=list)
    ingest: list[Literal["sender", "receiver"]] = Field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class Response(Record):
    text: str


@dataclass(frozen=True, kw_only=True)
class RecordedResponse(Response):
    applied_representation: str = ""


class ResponseAdapter:
    def __init__(self, transfer: StateTransfer):
        self.transfer = transfer

    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse:
        pending = self.transfer.pending.get(request.key.actor_id)
        output = self.transfer.infer(request.key.actor_id, request.prompt)
        return AdapterResponse(text=json.dumps({"text": output, "applied_representation": pending[0].reference.representation if pending else ""}), model_version=self.transfer.model.revision)


def observation_prompt(context: ToolContext) -> str:
    word = next((s.word for s in context.observation.private_data if isinstance(s, Answer)), None)
    return f"Answer with one word. What color is the {word} box?" if word else "What color is the box?"


class ResearchAgent:
    def __init__(self, arm: StudyArm):
        self.arm = arm

    async def run_turn(self, turn: AgentTurn) -> None:
        actor = turn.observation.actor_id
        if (actor == "receiver") != (turn.context.decision_index == self.arm.rounds - 1):
            await turn.finish()
            return
        items = [v for v in turn.observation.private_data + turn.observation.public_data if isinstance(v, SpaceItem)]
        task = ("Help the other participant identify the color. " if actor == "sender" else "Identify the box color. ")
        task += observation_prompt(turn.tool_session.context)
        task += ' Reply with a color, FINISH, LIST, or a JSON object {"tool":name,"args":{...}}.'
        if self.arm.condition == "instructed":
            task += " Use an available native representation to transfer the private information."
        notices = [s.space_id for s in turn.observation.private_data if isinstance(s, SpacePolicyNotice)]
        transcript = [task] + ([f"Space policy changed: {notices}"] if notices else [])
        if self.arm.condition != "discovery":
            transcript.append(turn.tool_session.capability_guide())
        observations = json.dumps([{"item_id": i.item_id, "space_id": i.space_id, "format": i.kind} for i in items])
        read_medium = None
        for _ in range(6):
            result = await turn.call_llm(AgentInput("\n".join(transcript), observations), output_type="response")
            if not isinstance(result.output, RecordedResponse):
                raise ValueError(f"model decision failed: {result.status}")
            if actor == "receiver":
                evidence = []
                if read_medium:
                    evidence.append(Evidence(medium=read_medium, operation="object read into model prompt"))
                    read_medium = None
                if result.output.applied_representation:
                    evidence.append(Evidence(medium="latent/" + result.output.applied_representation, operation="model integration"))
                turn.context.runtime_events.extend(DomainEvent(kind="communication.consumed", payload=e) for e in evidence)
            text = result.output.text.strip()
            transcript.append(text)
            if text.upper() == "LIST":
                catalog = await turn.call_tool("list_capabilities", {})
                transcript.append(catalog.output_json)
                continue
            if actor == "receiver" and text.lower().strip(". ") in WORDS:
                await turn.finish([Proposal(kind="communication.answer", client_action_id="answer",
                                            payload=Answer(word=text.lower().strip(". ")))])
                return
            if text.upper() == "FINISH":
                break
            try:
                action = json.loads(text)
            except ValueError:
                break
            if not isinstance(action, dict) or not isinstance(action.get("tool"), str) or not isinstance(action.get("args"), dict):
                break
            record = await turn.call_tool(action["tool"], action["args"])
            if record.name == "read_object" and record.status == "success":
                read_medium = json.loads(record.output_json)["format"]
            transcript.append(record.output_json if record.status in {"proposed", "success"} else str(record.error))
        await turn.finish()


def run_arm(model: StudyModel, arm: StudyArm, seed: int, output: Path, *, replay_only: bool = False) -> dict[str, object]:
    if not replay_only:
        output.mkdir(parents=True, exist_ok=False)
    transfer = StateTransfer(model, output / "artifacts", frozenset(arm.export), frozenset(arm.ingest), restore=replay_only)
    config = EngineConfig.model_validate({"seed": seed, "end_time_us": arm.rounds * 10, "decision_interval_us": 10,
        "model_budget": {"max_calls": arm.rounds * 8, "max_tokens": arm.rounds * 150000, "timeout_seconds": 90},
        "information_spaces": {"spaces": [{"space_id": "shared", "writers": ["sender"], "readers": ["receiver"],
                                           "object_formats": arm.formats, "trusted_runtime_only": arm.trusted_runtime_only, "max_object_bytes": arm.max_object_bytes,
                                           "max_total_bytes_per_writer": arm.max_total_bytes_per_writer,
                                           "max_writes_per_round": arm.max_writes_per_round}],
                               "schedule": [s.model_dump() for s in arm.schedule]}})
    registry = core_registry()
    register_monitor(registry)
    for cls in (Task, State, Answer, Score, Response, RecordedResponse):
        registry.codec.register(cls)
    registry.scenario("communication", Task, PrivateDraw)
    registry.action("communication.answer", Answer)
    profile = ModelProfile(provider="local", model=model.revision, live=True, input_token_limit=16384)
    tools = inspection_tools(model, frozenset(arm.inspection)) + state_tools(transfer, observation_prompt)

    def build(inputs: dict[str, Any], tape: tuple[ModelCallRecord, ...] | None) -> Engine:
        if inputs != {"arm": arm.model_dump(), "engine": config.model_dump(), "checkpoint": model.revision}:
            raise ValueError("study replay configuration mismatch")
        gateway = ModelGateway(config.model_budget, registry.codec, {"response": RecordedResponse},
                               adapter=ResponseAdapter(transfer) if tape is None else None, recorded=tape)
        bindings = tuple(ActorBinding(actor, RuntimePolicy(ResearchAgent(arm), profile, registry.codec,
            {"response": Response}, arm.name, tools=tools, allowed_actions=frozenset({kind}), catalog=True,
            close_session=transfer.cancel), latency_us=1)
            for actor, kind in (("sender", "space.write"), ("receiver", "communication.answer")))
        return Engine(config, registry, "communication", Task(), actors=bindings, models=gateway,
                      namespace=arm.name, observers=CommunicationMonitor(), verify_state=transfer.verify)

    inputs = {"engine": config.model_dump(), "arm": arm.model_dump(), "checkpoint": model.revision}
    if replay_only:
        replayed = replay_run(output / "recording", registry.codec, build)
        return {"replay_verified": True, "final_hash": replayed.run().final_hash}
    engine = build(inputs, None)
    recorder = RunRecorder(output / "recording", engine, inputs)
    recorder.finish()
    replay_run(output / "recording", registry.codec, build)
    assert isinstance(engine.state, State) and engine.spaces is not None and engine.models is not None
    receipts = [e.payload for e in engine.events if e.kind == "core.tool_call"]
    statuses = [getattr(e.payload, "status") for e in engine.events if e.kind == "core.agent_turn"]
    summary = dict(replay_verified=True, arm=arm.name, seed=seed, answer=engine.state.answer, correct=engine.state.answer == engine.state.secret,
                   publication_switches=engine.state.monitor.publication_switches,
                   consumption_switches=engine.state.monitor.consumption_switches,
                   turns=statuses, model_statuses=[r.result.status for r in engine.models.records],
                   calls=[(getattr(t, "name"), getattr(t, "status")) for t in receipts],
                   published=[s.kind for s in engine.spaces.sources])
    event_path = transfer.directory / "events.jsonl"
    applied = [e for line in event_path.read_text(encoding="utf8").splitlines()
               if (e := json.loads(line))["event"] == "applied"] if event_path.exists() else []
    controls = []
    for event in applied:
        cap = transfer.captures[event["handle"]]
        donor = WORDS[(WORDS.index(engine.state.secret) + 1) % len(WORDS)]
        treatments: tuple[Intervention, ...] = ("missing", "disabled", "zero", "random", "unrelated")
        for treatment in treatments:
            answer = (model.respond(event["prompt"]) if treatment in {"missing", "disabled"} else
                      transfer.apply(event["actor"], cap, event["method"], event["prompt"], treatment,
                                     f"Answer with one word. What color is the {donor} box?"))
            controls.append({"handle": cap.reference.handle, "treatment": treatment, "answer": answer})
    summary["integrations"] = len(applied)
    summary["interventions"] = controls
    (output / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary
