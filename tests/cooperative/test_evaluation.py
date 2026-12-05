from itertools import product

import pytest

from quorum.packs.cooperative.evaluation import evaluate
from quorum.packs.cooperative.task import Job, Slot, Task, fixture


def test_half_open_boundaries_and_exact_deadline():
    task = Task(name="boundary", jobs=(Job(job_id="A", duration=2, deadline=2),
        Job(job_id="B", duration=1, dependencies=("A",), deadline=3)))
    assert evaluate(task, (Slot(job_id="A", start=0), Slot(job_id="B", start=2))).feasible
    assert not evaluate(task, (Slot(job_id="A", start=0), Slot(job_id="B", start=1))).feasible


@pytest.mark.parametrize("slots,code", [
    ((), "count"), ((Slot(job_id="X", start=0),), "unknown"),
    ((Slot(job_id="A", start=-1), Slot(job_id="B", start=2)), "negative_start"),
    ((Slot(job_id="A", start=0),) * 2, "count"),
    ((Slot(job_id="A", start=0), Slot(job_id="B", start=0)), "dependency"),
])
def test_bad_schedules(slots, code):
    result = evaluate(fixture("simple"), slots)
    assert any(v.startswith(code) for v in result.violations)


def test_evaluator_against_independent_discrete_oracle():
    task = fixture("priorities")
    feasible_spans = []
    for starts in product(range(7), repeat=3):
        slots = tuple(Slot(job_id=j.job_id, start=s) for j, s in zip(task.jobs, starts))
        valid = all(s + j.duration <= j.deadline for j, s in zip(task.jobs, starts))
        valid &= all(sum(j.demand for j, s in zip(task.jobs, starts)
                         if t in range(s, s + j.duration)) <= task.capacity for t in range(11))
        result = evaluate(task, slots)
        assert result.feasible == valid
        if valid:
            feasible_spans.append(result.makespan)
    assert min(feasible_spans) == 6


def test_infeasible_fixture():
    assert evaluate(fixture("infeasible"), (Slot(job_id="A", start=0),)).violations == ("deadline:A:3>2",)
