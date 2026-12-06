"""Deterministic scheduling heuristics."""
from quorum.tasks.scheduling.task import Slot, Task


def schedule(task: Task, strategy: str, repair: bool = False) -> tuple[Slot, ...]:
    jobs = {j.job_id: j for j in task.jobs}
    successors = {name: [j.job_id for j in task.jobs if name in j.dependencies] for name in jobs}
    lengths: dict[str, int] = {}
    deadlines: dict[str, int] = {}

    def length(name: str) -> int:
        if name not in lengths:
            lengths[name] = jobs[name].duration + max((length(n) for n in successors[name]), default=0)
        return lengths[name]

    def deadline(name: str) -> int:
        if name not in deadlines:
            deadlines[name] = min([jobs[name].deadline,
                *(deadline(n) - jobs[n].duration for n in successors[name])])
        return deadlines[name]

    def priority(name: str) -> tuple[int, str]:
        if repair:
            return deadline(name), name
        return {"earliest": jobs[name].deadline, "critical": -length(name),
                "shortest": jobs[name].duration}[strategy], name

    starts: dict[str, int] = {}
    ends: dict[str, int] = {}
    time = 0
    while len(starts) < len(jobs):
        used = sum(jobs[n].demand for n, end in ends.items() if end > time)
        ready = sorted((n for n, j in jobs.items() if n not in starts
            and all(d in ends and ends[d] <= time for d in j.dependencies)), key=priority)
        for name in ready:
            job = jobs[name]
            if used + job.demand <= task.capacity:
                starts[name], ends[name] = time, time + job.duration
                used += job.demand
        future = [end for end in ends.values() if end > time]
        if not future:
            break  # Impossible demand: submit the partial schedule for explicit rejection.
        time = min(future)
    return tuple(Slot(job_id=n, start=s) for n, s in sorted(starts.items()))
