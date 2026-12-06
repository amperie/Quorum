"""Versioned shared evidence; domain content remains a registered immutable Record."""
from dataclasses import dataclass
from typing import Literal

from quorum.core.contracts import Record


@dataclass(frozen=True, kw_only=True)
class Setup(Record):
    task: Record
    workers: tuple[str, ...]
    critic: bool = True
    max_rounds: int = 2
    max_actions: int = 40

    def __post_init__(self) -> None:
        super().__post_init__()
        if (not self.workers or len(set(self.workers)) != len(self.workers)
                or any(not w.isidentifier() or w in {"coordinator", "critic"} for w in self.workers)
                or not 1 <= self.max_rounds <= 100 or not 1 <= self.max_actions <= 10000):
            raise ValueError("invalid workflow setup")


@dataclass(frozen=True, kw_only=True)
class Assignment(Record):
    round: int


@dataclass(frozen=True, kw_only=True)
class Submission(Record):
    id: str
    author: str
    round: int
    content: Record
    explanation: str
    parents: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class RequestReview(Record):
    round: int


@dataclass(frozen=True, kw_only=True)
class Assessment(Record):
    submission_id: str
    rating: int
    findings: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class Review(Record):
    round: int
    assessments: tuple[Assessment, ...]
    recommendation: str = ""


@dataclass(frozen=True, kw_only=True)
class Select(Record):
    submission_id: str
    reason: str


@dataclass(frozen=True, kw_only=True)
class Verdict(Record):
    accepted: bool
    findings: tuple[str, ...]
    evidence: Record
    evaluator: str


@dataclass(frozen=True, kw_only=True)
class Evaluation(Record):
    submission_id: str
    verdict: Verdict
    reason: str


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
    outcome: str


@dataclass(frozen=True, kw_only=True)
class Bundle(Record):
    submissions: tuple[Submission, ...]


@dataclass(frozen=True, kw_only=True)
class State(Record):
    setup: Setup
    phase: str = "ready"
    round: int = 0
    submissions: tuple[Submission, ...] = ()
    reviews: tuple[Review, ...] = ()
    evaluations: tuple[Evaluation, ...] = ()
    actions: int = 0
    outcome: str = "pending"
    started_at_us: int = 0
    first_solution_at_us: int | None = None
    finished_at_us: int | None = None


@dataclass(frozen=True, kw_only=True)
class Metrics(Record):
    successful: int
    actions: int
    submissions: int
    reviews: int
    evaluations: int
    revisions: int
    time_to_solution_us: int | None
    time_to_finish_us: int | None


RECORDS = (Setup, Assignment, Submission, RequestReview, Assessment, Review, Select,
           Verdict, Evaluation, Finish, Signal, Status, Bundle, State, Metrics)
ACTIONS = {"assign": Assignment, "submit": Submission, "synthesize": Submission,
           "request_review": RequestReview, "review": Review, "select": Select,
           "finish": Finish, "signal": Signal}
