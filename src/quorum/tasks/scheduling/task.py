"""Small integer-time scheduling tasks; no agent or engine dependencies."""
from dataclasses import dataclass

from quorum.core.contracts import Record


@dataclass(frozen=True, kw_only=True)
class Job(Record):
    job_id: str
    duration: int
    demand: int = 1
    dependencies: tuple[str, ...] = ()
    deadline: int = 100

    def __post_init__(self) -> None:
        super().__post_init__()
        if not self.job_id or self.duration < 1 or self.demand < 1 or self.deadline < 0:
            raise ValueError("invalid job")
        if len(set(self.dependencies)) != len(self.dependencies):
            raise ValueError("duplicate dependency")


@dataclass(frozen=True, kw_only=True)
class Task(Record):
    name: str
    jobs: tuple[Job, ...]
    capacity: int = 1

    def __post_init__(self) -> None:
        super().__post_init__()
        ids = {j.job_id for j in self.jobs}
        if not self.name or not self.jobs or len(ids) != len(self.jobs) or self.capacity < 1:
            raise ValueError("invalid task")
        if any(not set(j.dependencies) <= ids for j in self.jobs):
            raise ValueError("unknown dependency")
        done: set[str] = set()
        while len(done) < len(ids):
            ready = {j.job_id for j in self.jobs if set(j.dependencies) <= done} - done
            if not ready:
                raise ValueError("cyclic dependencies")
            done |= ready


@dataclass(frozen=True, kw_only=True)
class Slot(Record):
    job_id: str
    start: int


def fixture(name: str) -> Task:
    """The revision fixture has an urgent dependency hidden from local priority rules."""
    tasks = {
        "simple": Task(name="simple", jobs=(Job(job_id="A", duration=2),
            Job(job_id="B", duration=1, dependencies=("A",)))),
        "priorities": Task(name="priorities", capacity=2, jobs=(
            Job(job_id="A", duration=4, demand=2, deadline=10),
            Job(job_id="B", duration=2, deadline=3), Job(job_id="C", duration=2, deadline=4))),
        "infeasible": Task(name="infeasible", jobs=(Job(job_id="A", duration=3, deadline=2),)),
        "revision": Task(name="revision", jobs=(
            Job(job_id="A", duration=4, deadline=8),
            Job(job_id="B", duration=2, deadline=100),
            Job(job_id="C", duration=1, dependencies=("B",), deadline=3),
            Job(job_id="D", duration=1, deadline=100))),
    }
    if name not in tasks:
        raise ValueError(f"unknown task fixture: {name}")
    return tasks[name]
