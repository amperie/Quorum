from dataclasses import replace

import pytest

from quorum.bootstrap import core_registry
from quorum.packs.cooperative.task import Job, Slot, Task, fixture


@pytest.mark.parametrize("name", ["simple", "priorities", "infeasible", "revision"])
def test_fixture_roundtrip(name):
    codec = core_registry().codec
    for cls in (Job, Task, Slot):
        codec.register(cls)
    task = fixture(name)
    assert codec.loads(codec.dumps(task)) == task


@pytest.mark.parametrize("jobs", [(), (Job(job_id="A", duration=1),) * 2,
    (Job(job_id="A", duration=1, dependencies=("missing",)),),
    (Job(job_id="A", duration=1, dependencies=("A",)),)])
def test_invalid_tasks(jobs):
    with pytest.raises(ValueError):
        Task(name="bad", jobs=jobs)


def test_strict_types_and_capacity_infeasibility():
    with pytest.raises(ValueError):
        Job(job_id="A", duration=True)
    with pytest.raises(ValueError):
        replace(fixture("simple"), capacity=0)
    # Impossible jobs are valid problem inputs, not configuration errors.
    assert Task(name="impossible", jobs=(Job(job_id="A", duration=1, demand=2),)).capacity == 1
