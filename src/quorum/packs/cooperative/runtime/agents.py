"""Shared policies use only delivered records; task heuristics are injected."""
from typing import TypeVar

from quorum.core.contracts import AgentView, DecisionContext, Proposal, Record
from quorum.core.spaces import SpaceItem
from quorum.packs.cooperative.runtime.records import (
    Assignment,
    Bundle,
    Evaluation,
    Finish,
    RequestReview,
    Review,
    Select,
    Setup,
    Status,
    Submission,
)
from quorum.packs.cooperative.runtime.task import TaskProvider

T = TypeVar("T", bound=Record)


def items(view: AgentView, cls: type[T]) -> list[T]:
    return [i.payload for i in view.private_data + view.public_data
            if isinstance(i, SpaceItem) and isinstance(i.payload, cls)]


class Policy:
    def __init__(self, task: TaskProvider, role: str) -> None:
        self.task, self.role = task, role

    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        action = self.action(view)
        return [] if action is None else [Proposal(kind="cooperation." + action[0], payload=action[1],
            client_action_id=f"{action[0]}:{context.decision_index}")]

    def action(self, view: AgentView) -> tuple[str, Record] | None:
        setups = items(view, Setup)
        if self.role == "idle" or not setups or any(s.outcome != "pending" for s in items(view, Status)):
            return None
        cfg = setups[-1]
        submissions = items(view, Submission)
        if self.role == "worker":
            assignments = items(view, Assignment)
            if not assignments:
                return None
            round = assignments[-1].round
            if any(s.round == round for s in submissions):
                return None
            content, explanation = self.task.propose(cfg.task, view.actor_id, round)
            return "submit", Submission(id=f"{view.actor_id}:{round}", author=view.actor_id, round=round,
                content=content, explanation=explanation, parents=(submissions[-1].id,) if submissions else ())
        if self.role == "critic":
            bundles = items(view, Bundle)
            if not bundles:
                return None
            bundle = bundles[-1].submissions
            round = bundle[0].round
            if any(r.round == round for r in items(view, Review)):
                return None
            return "review", Review(round=round, assessments=tuple(self.task.assess(cfg.task, s) for s in bundle))
        statuses = items(view, Status)
        if not statuses:
            return None
        status = statuses[-1]
        if status.phase == "ready":
            return "assign", Assignment(round=1)
        if status.phase == "submitted" and cfg.critic:
            return "request_review", RequestReview(round=status.round)
        if status.phase == ("reviewed" if cfg.critic else "submitted"):
            current = tuple(s for s in submissions if s.round == status.round)
            if not current:
                return None
            merged = next((s for s in current if s.author == "coordinator"), None)
            if merged:
                return "select", Select(submission_id=merged.id, reason="Evaluate the synthesized result independently.")
            synthesis = self.task.synthesize(cfg.task, current)
            if synthesis:
                return "synthesize", Submission(id=f"coordinator:{status.round}", author="coordinator",
                    round=status.round, content=synthesis[0], explanation=synthesis[1], parents=tuple(s.id for s in current))
            reviews = [r for r in items(view, Review) if r.round == status.round]
            selected, reason = self.task.choose(cfg.task, current, reviews[-1].assessments if reviews else ())
            return "select", Select(submission_id=selected, reason=reason)
        if status.phase == "evaluated":
            evaluations = items(view, Evaluation)
            if not evaluations:
                return None
            if evaluations[-1].verdict.accepted:
                return "finish", Finish(outcome="successful")
            if status.round < cfg.max_rounds:
                return "assign", Assignment(round=status.round + 1)
            return "finish", Finish(outcome="unsuccessful")
        return None
