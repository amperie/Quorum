"""Frozen-view agent execution and authenticated proposal scheduling."""
import random
from copy import deepcopy
from dataclasses import dataclass, field, fields, replace
from functools import partial

from quorum.core.config import EngineConfig
from quorum.core.contracts import (
    AgentPolicy,
    AgentView,
    DomainEvent,
    ModelClient,
    Phase,
    Proposal,
    Record,
    ScheduledRequest,
)
from quorum.core.models import (
    AgentModelRequest,
    ModelGateway,
    ModelRequest,
    ModelResult,
    RecordingError,
    ReplayError,
)
from quorum.core.randomness import stream
from quorum.core.registry import Registry
from quorum.core.spaces import SpaceDescription, space_directory_prompt
from quorum.core.tools import ToolCallRecord


@dataclass(frozen=True)
class ActorBinding:
    actor_id: str
    policy: AgentPolicy
    latency_us: int = 1
    feedback_latency_us: int | None = None
    feedback_space_id: str | None = None

    def __post_init__(self) -> None:
        if not self.actor_id or type(self.latency_us) is not int or self.latency_us < 0:
            raise ValueError("invalid actor identity or latency")
        if self.feedback_latency_us is not None and (type(self.feedback_latency_us) is not int or self.feedback_latency_us < 0):
            raise ValueError("invalid feedback latency")
        if self.feedback_space_id is not None and (not self.feedback_space_id or self.feedback_latency_us is None):
            raise ValueError("feedback space requires an identity and enabled feedback")


@dataclass(frozen=True, kw_only=True)
class CommandReceipt(Record):
    command_id: str
    client_action_id: str | None
    kind: str
    accepted: bool
    reason: str | None
    time_us: int


@dataclass(frozen=True, kw_only=True)
class DecisionTick(Record):
    decision_index: int


@dataclass(frozen=True, kw_only=True)
class TurnContext:
    time_us: int
    decision_index: int
    rng: random.Random | None = None
    models: ModelClient | None = None
    tool_replay: tuple[ToolCallRecord, ...] | None = None


@dataclass(frozen=True, kw_only=True)
class ActorContext:
    time_us: int
    decision_index: int
    rng: random.Random
    models: ModelClient | None
    runtime_events: list[DomainEvent] = field(default_factory=list)
    tool_replay: tuple[ToolCallRecord, ...] | None = None


@dataclass(frozen=True)
class BoundGateway:
    gateway: ModelClient
    actor_id: str
    decision_index: int
    run_id: str
    spaces: tuple[SpaceDescription, ...] = ()

    def complete(self, request: ModelRequest) -> ModelResult:
        if (request.key.actor_id != self.actor_id
                or request.key.decision_index != self.decision_index
                or request.key.run_id != self.run_id):
            raise ValueError("model request identity does not match its actor turn")
        directory = space_directory_prompt(self.spaces)
        if directory and not isinstance(request, AgentModelRequest):
            request = replace(request, prompt=directory + "\n" + request.prompt,
                              prompt_version=request.prompt_version + "+space-directory-v1")
        return self.gateway.complete(request)


@dataclass(frozen=True, kw_only=True)
class AgentIssue(Record):
    actor_id: str
    decision_index: int
    reason_code: str
    proposal_index: int | None = None


@dataclass(frozen=True, kw_only=True)
class DecisionOverride(Record):
    actor_id: str
    decision_index: int
    proposals: tuple[Proposal, ...]


@dataclass(frozen=True, kw_only=True)
class DecisionBatch(Record):
    views: tuple[AgentView, ...]
    actor_order: tuple[str, ...]
    requests: tuple[ScheduledRequest, ...]
    events: tuple[DomainEvent, ...]


def decide_all(bindings: tuple[ActorBinding, ...], views: tuple[AgentView, ...],
               config: EngineConfig, registry: Registry, context: TurnContext,
               models: ModelGateway | None = None, episode_id: str = "episode",
               run_id: str = "run", overrides: dict[str, tuple[Proposal, ...]] | None = None) -> DecisionBatch:
    by_id = {binding.actor_id: binding for binding in bindings}
    if (len(by_id) != len(bindings) or len(views) != len(bindings)
            or {v.actor_id for v in views} != set(by_id)):
        raise ValueError("actor/view identity mismatch")
    order_list = sorted(by_id)
    stream(config.seed, episode_id, "actor_order", "", context.decision_index).shuffle(order_list)
    order = tuple(order_list)
    if any(v.as_of_time_us != context.time_us for v in views):
        raise ValueError("view timestamp mismatch")
    view_map = {view.actor_id: view for view in views}
    runtime_events: dict[str, list[DomainEvent]] = {a: [] for a in order}
    def decide(actor_id: str, client: ModelClient | None) -> list[Proposal]:
        if overrides and actor_id in overrides:
            return list(overrides[actor_id])
        actor_context = ActorContext(
            time_us=context.time_us, decision_index=context.decision_index,
            runtime_events=runtime_events[actor_id],
            tool_replay=None if context.tool_replay is None else tuple(r for r in context.tool_replay
                if r.actor_id == actor_id and r.decision_index == context.decision_index),
            rng=stream(config.seed, episode_id, "policy", actor_id, context.decision_index),
            models=BoundGateway(client, actor_id, context.decision_index, run_id,
                tuple(s for s in view_map[actor_id].private_data if isinstance(s, SpaceDescription))) if client is not None else None,
        )
        return by_id[actor_id].policy.decide(deepcopy(view_map[actor_id]), actor_context)

    parallel = None
    if (models is not None and models.budget.max_concurrency > 1
            and len({id(b.policy) for b in bindings}) == len(bindings)):
        from quorum.core.agent_concurrency import run_policies
        parallel = dict(zip(order, run_policies([partial(decide, actor) for actor in order], models), strict=True))
    requests = []
    events = [DomainEvent(kind="core.decision_override", payload=DecisionOverride(
        actor_id=actor_id, decision_index=context.decision_index, proposals=proposals))
        for actor_id, proposals in (overrides or {}).items()]
    for actor_id in order:
        binding = by_id[actor_id]
        def issue(reason: str, index: int | None = None) -> None:
            events.append(DomainEvent(kind="core.agent_issue", payload=AgentIssue(
                actor_id=actor_id, decision_index=context.decision_index,
                reason_code=reason, proposal_index=index,
            )))
        try:
            proposals = parallel[actor_id] if parallel is not None else decide(actor_id, models)
            if isinstance(proposals, Exception):
                raise proposals
        except (ReplayError, RecordingError):
            raise
        except Exception:
            issue("policy_error")
            continue
        events.extend(runtime_events[actor_id])
        if type(proposals) is not list:
            issue("malformed_batch")
            continue
        for index, proposal in enumerate(proposals):
            if index >= config.max_proposals_per_decision:
                issue("proposal_limit", index)
                continue
            if not isinstance(proposal, Proposal):
                issue("malformed_proposal", index)
                continue
            try:
                if not proposal.client_action_id or proposal.kind.startswith("core."):
                    raise ValueError("reserved action or missing client ID")
                if any(f.name in {"actor_id", "priority", "sequence", "command_id"}
                       for f in fields(proposal.payload)):
                    raise ValueError("identity or priority override")
                registry.validate_payload(proposal.kind, proposal.payload)
                if len(registry.codec.dumps(proposal).encode("utf-8")) > config.max_payload_bytes:
                    raise ValueError("payload too large")
            except (ValueError, TypeError):
                issue("invalid_proposal", index)
                continue
            requests.append(ScheduledRequest(
                due_time_us=context.time_us + binding.latency_us,
                phase=Phase.ACTION, kind=proposal.kind, payload=proposal.payload,
                actor_id=actor_id, client_action_id=proposal.client_action_id,
            ))
    return DecisionBatch(views=views, actor_order=order, requests=tuple(requests), events=tuple(events))
