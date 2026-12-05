"""Role-authenticated, versioned cooperative workflow."""
from dataclasses import dataclass, replace
from typing import Literal

from quorum.core.contracts import Record
from quorum.packs.cooperative.evaluation import Evaluation, evaluate
from quorum.packs.cooperative.task import Slot, Task, fixture

STRATEGIES = ("earliest", "critical", "shortest")


@dataclass(frozen=True, kw_only=True)
class Config(Record):
    fixture: str = "revision"
    workers: tuple[str, ...] = STRATEGIES
    critic: bool = True
    max_rounds: int = 2
    max_actions: int = 40

    def __post_init__(self) -> None:
        super().__post_init__()
        fixture(self.fixture)
        if (not self.workers or len(set(self.workers)) != len(self.workers)
                or not set(self.workers) <= set(STRATEGIES)
                or not 1 <= self.max_rounds <= 10 or not 1 <= self.max_actions <= 1000):
            raise ValueError("invalid cooperative configuration")


@dataclass(frozen=True, kw_only=True)
class Assignment(Record):
    round: int
    repair: bool = False


@dataclass(frozen=True, kw_only=True)
class Candidate(Record):
    worker: str
    round: int
    slots: tuple[Slot, ...]
    explanation: str


@dataclass(frozen=True, kw_only=True)
class RequestReview(Record):
    round: int


@dataclass(frozen=True, kw_only=True)
class ReviewBundle(Record):
    round: int
    candidates: tuple[Candidate, ...]


@dataclass(frozen=True, kw_only=True)
class Assessment(Record):
    worker: str
    rating: int
    findings: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Review(Record):
    round: int
    assessments: tuple[Assessment, ...]
    recommendation: str = "Propagate successor deadlines to prerequisites."


@dataclass(frozen=True, kw_only=True)
class Select(Record):
    schema_version = 2
    worker: str
    round: int
    reason: str = ""


@dataclass(frozen=True, kw_only=True)
class Checked(Record):
    candidate: Candidate
    result: Evaluation


@dataclass(frozen=True, kw_only=True)
class Finish(Record):
    outcome: Literal["successful", "unsuccessful"]


@dataclass(frozen=True, kw_only=True)
class Signal(Record):
    name: Literal["start", "timeout"]


@dataclass(frozen=True, kw_only=True)
class Status(Record):
    phase: str
    round: int
    actions: int
    outcome: str


@dataclass(frozen=True, kw_only=True)
class Metrics(Record):
    schema_version = 2
    successful: int
    makespan: int | None
    actions: int
    evaluations: int
    revisions: int
    outcome: str
    time_to_solution_us: int | None = None
    time_to_finish_us: int | None = None
    remaining_violations: int | None = None


@dataclass(frozen=True, kw_only=True)
class State(Record):
    schema_version = 2
    config: Config
    task: Task
    phase: str = "ready"
    round: int = 0
    candidates: tuple[Candidate, ...] = ()
    reviews: tuple[Review, ...] = ()
    evaluations: tuple[Checked, ...] = ()
    actions: int = 0
    outcome: str = "pending"
    started_at_us: int = 0
    first_solution_at_us: int | None = None
    finished_at_us: int | None = None


def current(state: State) -> tuple[Candidate, ...]:
    return tuple(c for c in state.candidates if c.round == state.round)


def apply(state: State, actor: str | None, action: Record) -> State:
    """Validate and produce a new state; no I/O or implicit policy state."""
    if state.outcome != "pending":
        if actor is None and isinstance(action, Signal) and action.name == "timeout":
            return state
        raise ValueError("run_finished")
    if isinstance(action, Signal):
        if actor is not None:
            raise ValueError("system_only")
        return state if action.name == "start" else replace(state, phase="finished", outcome="budget_exhausted")
    cfg = state.config
    updated = state
    if isinstance(action, Assignment):
        if (actor != "coordinator" or state.phase not in {"ready", "evaluated"}
                or action.round != state.round + 1 or action.round > cfg.max_rounds
                or action.repair != (action.round > 1)
                or (state.evaluations and state.evaluations[-1].result.feasible)):
            raise ValueError("invalid_assignment")
        updated = replace(state, phase="working", round=action.round)
    elif isinstance(action, Candidate):
        if (actor != action.worker or actor not in cfg.workers or state.phase != "working"
                or action.round != state.round or any(c.worker == actor for c in current(state))):
            raise ValueError("invalid_submission")
        updated = replace(state, candidates=state.candidates + (action,))
        if len(current(updated)) == len(cfg.workers):
            updated = replace(updated, phase="submitted")
    elif isinstance(action, RequestReview):
        if actor != "coordinator" or not cfg.critic or state.phase != "submitted" or action.round != state.round:
            raise ValueError("invalid_review_request")
        updated = replace(state, phase="reviewing")
    elif isinstance(action, Review):
        if (actor != "critic" or state.phase != "reviewing" or action.round != state.round
                or sorted(a.worker for a in action.assessments) != sorted(cfg.workers)
                or any(not 0 <= a.rating <= 100 for a in action.assessments)):
            raise ValueError("invalid_review")
        updated = replace(state, phase="reviewed", reviews=state.reviews + (action,))
    elif isinstance(action, Select):
        candidates = [c for c in current(state) if c.worker == action.worker]
        if (actor != "coordinator" or action.round != state.round or len(candidates) != 1
                or state.phase != ("reviewed" if cfg.critic else "submitted")):
            raise ValueError("invalid_selection")
        candidate = candidates[0]
        checked = Checked(candidate=candidate, result=evaluate(state.task, candidate.slots))
        updated = replace(state, phase="evaluated", evaluations=state.evaluations + (checked,))
    elif isinstance(action, Finish):
        if actor != "coordinator" or state.phase != "evaluated":
            raise ValueError("invalid_finish")
        feasible = state.evaluations[-1].result.feasible
        if (action.outcome == "successful") != feasible:
            raise ValueError("unverified_outcome")
        updated = replace(state, phase="finished", outcome=action.outcome)
    else:
        raise ValueError("unknown_action")
    updated = replace(updated, actions=state.actions + 1)
    if updated.actions >= cfg.max_actions and updated.outcome == "pending":
        updated = replace(updated, phase="finished", outcome="budget_exhausted")
    return updated
