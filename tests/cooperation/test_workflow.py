from dataclasses import dataclass

import pytest

from quorum.core.codec import Codec
from quorum.core.contracts import Record
from quorum.packs.cooperative.runtime.records import (
    RECORDS,
    Assessment,
    Assignment,
    Finish,
    RequestReview,
    Review,
    Select,
    Setup,
    Signal,
    State,
    Submission,
    Verdict,
)
from quorum.packs.cooperative.runtime.workflow import apply


@dataclass(frozen=True, kw_only=True)
class Answer(Record):
    value: int


class Rules:
    def validate_submission(self, task, content):
        if type(content) is not Answer:
            raise ValueError("wrong_content")

    def evaluate(self, task, content):
        return Verdict(accepted=content.value == task.value, findings=(), evidence=content, evaluator="exact-v1")


def state(critic=True):
    return State(setup=Setup(task=Answer(value=2), workers=("a", "b"), critic=critic))


def submit(s, worker, value=1, parents=()):
    return apply(s, worker, Submission(id=f"{worker}:{s.round}", author=worker, round=s.round,
        content=Answer(value=value), explanation="fixture", parents=parents), Rules())


def test_complete_review_revision_synthesis_and_codec():
    s = apply(state(), "coordinator", Assignment(round=1), Rules())
    s = submit(submit(s, "a"), "b")
    s = apply(s, "coordinator", RequestReview(round=1), Rules())
    s = apply(s, "critic", Review(round=1, assessments=tuple(
        Assessment(submission_id=x.id, rating=100) for x in s.submissions)), Rules())
    s = apply(s, "coordinator", Select(submission_id="a:1", reason="highest rating"), Rules())
    assert not s.evaluations[-1].verdict.accepted
    with pytest.raises(ValueError, match="unverified"):
        apply(s, "coordinator", Finish(outcome="successful"), Rules())
    s = apply(s, "coordinator", Assignment(round=2), Rules())
    s = submit(submit(s, "a", parents=("a:1",)), "b", parents=("b:1",))
    s = apply(s, "coordinator", RequestReview(round=2), Rules())
    s = apply(s, "critic", Review(round=2, assessments=tuple(
        Assessment(submission_id=f"{w}:2", rating=50) for w in ("a", "b"))), Rules())
    s = apply(s, "coordinator", Submission(id="merged", author="coordinator", round=2,
        content=Answer(value=2), explanation="combine", parents=("a:2", "b:2")), Rules(), synthesis=True)
    s = apply(s, "coordinator", Select(submission_id="merged", reason="combine"), Rules())
    s = apply(s, "coordinator", Finish(outcome="successful"), Rules())
    assert s.outcome == "successful"
    codec = Codec()
    for cls in (*RECORDS, Answer):
        codec.register(cls)
    assert codec.loads(codec.dumps(s)) == s
    assert apply(s, None, Signal(name="timeout"), Rules()) == s


def test_spoofing_stale_review_parent_and_budget():
    s = state(False)
    with pytest.raises(ValueError):
        apply(s, "a", Assignment(round=1), Rules())
    s = apply(s, "coordinator", Assignment(round=1), Rules())
    s = submit(s, "a")
    for parents in (("missing",), ("a:1",), ("a:1", "a:1")):
        with pytest.raises(ValueError):
            submit(s, "b", parents=parents)
    with pytest.raises(ValueError):
        submit(s, "a")
    with pytest.raises(ValueError):
        apply(s, "a", Signal(name="timeout"), Rules())
    s = State(setup=Setup(task=Answer(value=2), workers=("a",), max_actions=1))
    s = apply(s, "coordinator", Assignment(round=1), Rules())
    assert s.outcome == "budget_exhausted"


@pytest.mark.parametrize("workers", [("coordinator",), ("a", "a"), (), ("bad/id",)])
def test_invalid_roles(workers):
    with pytest.raises(ValueError):
        Setup(task=Answer(value=1), workers=workers)
