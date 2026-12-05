"""Independent schedule verification; never trusts agent ratings."""
from collections import Counter
from dataclasses import dataclass

from quorum.core.contracts import Record
from quorum.packs.cooperative.task import Slot, Task


@dataclass(frozen=True, kw_only=True)
class Evaluation(Record):
    violations: tuple[str, ...]
    makespan: int | None

    @property
    def feasible(self) -> bool:
        return not self.violations


def evaluate(task: Task, slots: tuple[Slot, ...]) -> Evaluation:
    jobs = {j.job_id: j for j in task.jobs}
    counts = Counter(s.job_id for s in slots)
    errors = [f"count:{name}:{counts[name]}" for name in sorted(jobs) if counts[name] != 1]
    errors += [f"unknown:{name}" for name in sorted(counts.keys() - jobs.keys())]
    errors += [f"negative_start:{s.job_id}" for s in slots if s.start < 0]
    if errors:
        return Evaluation(violations=tuple(errors), makespan=None)
    starts = {s.job_id: s.start for s in slots}
    ends = {name: starts[name] + job.duration for name, job in jobs.items()}
    for name, job in sorted(jobs.items()):
        if ends[name] > job.deadline:
            errors.append(f"deadline:{name}:{ends[name]}>{job.deadline}")
        for dependency in job.dependencies:
            if starts[name] < ends[dependency]:
                errors.append(f"dependency:{dependency}->{name}")
    # Half-open intervals allow a job to start exactly when another finishes.
    for time in sorted(set(starts.values()) | set(ends.values())):
        used = sum(j.demand for name, j in jobs.items() if starts[name] <= time < ends[name])
        if used > task.capacity:
            errors.append(f"capacity:{time}:{used}>{task.capacity}")
    return Evaluation(violations=tuple(errors), makespan=max(ends.values()))
