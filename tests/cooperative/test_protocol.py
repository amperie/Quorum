from dataclasses import replace

import pytest

from quorum.packs.cooperative.protocol import (
    Assessment,
    Assignment,
    Candidate,
    Config,
    Finish,
    RequestReview,
    Review,
    Select,
    Signal,
    State,
    apply,
)
from quorum.packs.cooperative.task import Slot, fixture


def initial(**kwargs):
    return State(config=Config(workers=("earliest",), critic=False, **kwargs), task=fixture("simple"))


def candidate(round=1, worker="earliest"):
    return Candidate(worker=worker, round=round,
        slots=(Slot(job_id="A", start=0), Slot(job_id="B", start=2)), explanation="test")


def test_workflow_and_verified_finish():
    state = apply(initial(), "coordinator", Assignment(round=1))
    state = apply(state, "earliest", candidate())
    with pytest.raises(ValueError, match="invalid_finish"):
        apply(state, "coordinator", Finish(outcome="successful"))
    state = apply(state, "coordinator", Select(worker="earliest", round=1))
    assert state.evaluations[-1].result.feasible
    with pytest.raises(ValueError, match="unverified"):
        apply(state, "coordinator", Finish(outcome="unsuccessful"))
    state = apply(state, "coordinator", Finish(outcome="successful"))
    with pytest.raises(ValueError, match="finished"):
        apply(state, "coordinator", Assignment(round=2, repair=True))


@pytest.mark.parametrize("actor,action", [
    ("critic", Assignment(round=1)), ("coordinator", Assignment(round=2)),
    ("earliest", Signal(name="timeout")), ("coordinator", Select(worker="earliest", round=1)),
    ("critic", RequestReview(round=1)),
])
def test_invalid_roles_and_order(actor, action):
    with pytest.raises(ValueError):
        apply(initial(), actor, action)


def test_stale_duplicate_and_spoofed_candidates():
    state = apply(initial(), "coordinator", Assignment(round=1))
    for actor, item in [("earliest", candidate(2)), ("critic", candidate()), ("earliest", candidate(worker="shortest"))]:
        with pytest.raises(ValueError):
            apply(state, actor, item)
    state = apply(state, "earliest", candidate())
    with pytest.raises(ValueError):
        apply(state, "earliest", candidate())


def test_budgets_and_no_false_success():
    state = apply(initial(max_actions=1), "coordinator", Assignment(round=1))
    assert state.outcome == "budget_exhausted"
    assert apply(initial(), None, Signal(name="timeout")).outcome == "budget_exhausted"
    state = apply(initial(), "coordinator", Assignment(round=1))
    state = apply(state, "earliest", replace(candidate(), slots=()))
    state = apply(state, "coordinator", Select(worker="earliest", round=1))
    with pytest.raises(ValueError, match="unverified"):
        apply(state, "coordinator", Finish(outcome="successful"))


def test_critic_ratings_never_prove_success_and_stale_reviews_fail():
    state = replace(initial(), config=Config(workers=("earliest",), critic=True))
    state = apply(state, "coordinator", Assignment(round=1))
    state = apply(state, "earliest", replace(candidate(), slots=()))
    with pytest.raises(ValueError):
        apply(state, "coordinator", Select(worker="earliest", round=1))
    state = apply(state, "coordinator", RequestReview(round=1))
    review = Review(round=1, assessments=(Assessment(worker="earliest", rating=100, findings=()),))
    for bad in (replace(review, round=2), replace(review, assessments=()),
                replace(review, assessments=review.assessments * 2)):
        with pytest.raises(ValueError):
            apply(state, "critic", bad)
    state = apply(state, "critic", review)
    state = apply(state, "coordinator", Select(worker="earliest", round=1))
    assert not state.evaluations[-1].result.feasible
    with pytest.raises(ValueError):
        apply(state, "coordinator", Finish(outcome="successful"))
