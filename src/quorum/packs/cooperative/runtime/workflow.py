"""Authenticated bounded workflow; no task-specific state, rules, or imports."""
from dataclasses import replace
from typing import Protocol

from quorum.core.contracts import Record
from quorum.packs.cooperative.runtime.records import (
    Assignment,
    Evaluation,
    Finish,
    RequestReview,
    Review,
    Select,
    Signal,
    State,
    Submission,
    Verdict,
)


class TaskRules(Protocol):
    def validate_submission(self, task: Record, content: Record) -> None: ...
    def evaluate(self, task: Record, content: Record) -> Verdict: ...


def current(state: State) -> tuple[Submission, ...]:
    return tuple(s for s in state.submissions if s.round == state.round)


def apply(state: State, actor: str | None, action: Record, rules: TaskRules,
          *, synthesis: bool = False) -> State:
    """Pure validation/transition. Ratings never substitute for evaluation."""
    if state.outcome != "pending":
        if actor is None and isinstance(action, Signal) and action.name == "timeout":
            return state
        raise ValueError("workflow_finished")
    if isinstance(action, Signal):
        if actor is not None:
            raise ValueError("system_only")
        return state if action.name == "start" else replace(state, phase="finished", outcome="budget_exhausted")
    cfg = state.setup
    updated = state
    if isinstance(action, Assignment):
        if (actor != "coordinator" or state.phase not in {"ready", "evaluated"}
                or action.round != state.round + 1 or action.round > cfg.max_rounds
                or (state.evaluations and state.evaluations[-1].verdict.accepted)):
            raise ValueError("invalid_assignment")
        updated = replace(state, phase="working", round=action.round)
    elif isinstance(action, Submission):
        known = {s.id: s for s in state.submissions}
        if (not action.id or action.id in known or action.author != actor or action.round != state.round
                or len(set(action.parents)) != len(action.parents) or any(p not in known for p in action.parents)):
            raise ValueError("invalid_submission_identity")
        if synthesis:
            if (actor != "coordinator" or len(action.parents) < 2
                    or state.phase != ("reviewed" if cfg.critic else "submitted")
                    or any(s.author == actor for s in current(state))):
                raise ValueError("invalid_synthesis")
        elif (actor not in cfg.workers or state.phase != "working"
                or any(s.author == actor for s in current(state))
                or any(known[p].author != actor for p in action.parents)):
            raise ValueError("invalid_worker_submission")
        rules.validate_submission(cfg.task, action.content)
        updated = replace(state, submissions=state.submissions + (action,))
        if not synthesis and len(current(updated)) == len(cfg.workers):
            updated = replace(updated, phase="submitted")
    elif isinstance(action, RequestReview):
        if actor != "coordinator" or not cfg.critic or state.phase != "submitted" or action.round != state.round:
            raise ValueError("invalid_review_request")
        updated = replace(state, phase="reviewing")
    elif isinstance(action, Review):
        if (actor != "critic" or state.phase != "reviewing" or action.round != state.round
                or sorted(a.submission_id for a in action.assessments) != sorted(s.id for s in current(state))
                or any(not 0 <= a.rating <= 100 for a in action.assessments)):
            raise ValueError("invalid_review")
        updated = replace(state, phase="reviewed", reviews=state.reviews + (action,))
    elif isinstance(action, Select):
        selected = next((s for s in current(state) if s.id == action.submission_id), None)
        if actor != "coordinator" or selected is None or state.phase != ("reviewed" if cfg.critic else "submitted"):
            raise ValueError("invalid_selection")
        verdict = rules.evaluate(cfg.task, selected.content)
        if type(verdict) is not Verdict or not verdict.evaluator:
            raise ValueError("invalid_evaluator_result")
        updated = replace(state, phase="evaluated", evaluations=state.evaluations + (
            Evaluation(submission_id=selected.id, verdict=verdict, reason=action.reason),))
    elif isinstance(action, Finish):
        if actor != "coordinator" or state.phase != "evaluated":
            raise ValueError("invalid_finish")
        if (action.outcome == "successful") != state.evaluations[-1].verdict.accepted:
            raise ValueError("unverified_outcome")
        updated = replace(state, phase="finished", outcome=action.outcome)
    else:
        raise ValueError("unknown_action")
    updated = replace(updated, actions=state.actions + 1)
    if updated.actions >= cfg.max_actions and updated.outcome == "pending":
        updated = replace(updated, phase="finished", outcome="budget_exhausted")
    return updated
