"""Frozen-view agent execution and authenticated proposal scheduling."""
import hashlib
from copy import deepcopy
from dataclasses import dataclass, fields

from quorum.core.config import EngineConfig
from quorum.core.contracts import (
    AgentPolicy,
    AgentView,
    DomainEvent,
    Phase,
    Proposal,
    Record,
    ScheduledRequest,
)
from quorum.core.registry import Registry


@dataclass(frozen=True)
class ActorBinding:
    actor_id: str
    policy: AgentPolicy
    latency_us: int = 1

    def __post_init__(self) -> None:
        if not self.actor_id or type(self.latency_us) is not int or self.latency_us < 0:
            raise ValueError("invalid actor identity or latency")


@dataclass(frozen=True, kw_only=True)
class DecisionTick(Record):
    decision_index: int


@dataclass(frozen=True, kw_only=True)
class TurnContext:
    time_us: int
    decision_index: int


@dataclass(frozen=True, kw_only=True)
class AgentIssue(Record):
    actor_id: str
    decision_index: int
    reason_code: str
    proposal_index: int | None = None


@dataclass(frozen=True, kw_only=True)
class DecisionBatch(Record):
    views: tuple[AgentView, ...]
    actor_order: tuple[str, ...]
    requests: tuple[ScheduledRequest, ...]
    events: tuple[DomainEvent, ...]


def decide_all(bindings: tuple[ActorBinding, ...], views: tuple[AgentView, ...],
               config: EngineConfig, registry: Registry, context: TurnContext) -> DecisionBatch:
    by_id = {binding.actor_id: binding for binding in bindings}
    if (len(by_id) != len(bindings) or len(views) != len(bindings)
            or {v.actor_id for v in views} != set(by_id)):
        raise ValueError("actor/view identity mismatch")
    # Stable hash ranks form a seeded actor permutation independent of call completion.
    order = tuple(sorted(by_id, key=lambda actor: (
        hashlib.sha256(f"{config.seed}:actors:{context.decision_index}:{actor}".encode()).digest(),
        actor,
    )))
    if any(v.as_of_time_us != context.time_us for v in views):
        raise ValueError("view timestamp mismatch")
    view_map = {view.actor_id: view for view in views}
    requests = []
    events = []
    for actor_id in order:
        binding = by_id[actor_id]
        def issue(reason: str, index: int | None = None) -> None:
            events.append(DomainEvent(kind="core.agent_issue", payload=AgentIssue(
                actor_id=actor_id, decision_index=context.decision_index,
                reason_code=reason, proposal_index=index,
            )))
        try:
            proposals = binding.policy.decide(deepcopy(view_map[actor_id]), context)
        except Exception:
            issue("policy_error")
            continue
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
