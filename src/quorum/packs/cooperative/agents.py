"""Stateless policies: decisions are reconstructed solely from delivered space records."""
from typing import TypeVar

from quorum.core.contracts import AgentView, DecisionContext, Proposal, Record
from quorum.core.spaces import SpaceItem
from quorum.packs.cooperative.protocol import (
    Assessment,
    Assignment,
    Candidate,
    Checked,
    Config,
    Finish,
    RequestReview,
    Review,
    ReviewBundle,
    Select,
    Status,
)
from quorum.packs.cooperative.task import Slot, Task

T = TypeVar("T", bound=Record)


def items(view: AgentView, cls: type[T]) -> list[T]:
    return [item.payload for item in view.private_data + view.public_data
            if isinstance(item, SpaceItem) and isinstance(item.payload, cls)]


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


def propose(kind: str, payload: Record, context: DecisionContext) -> list[Proposal]:
    return [Proposal(kind=f"cooperative.{kind}", payload=payload,
        client_action_id=f"{kind}:{context.decision_index}")]


class Worker:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        tasks, assignments = items(view, Task), items(view, Assignment)
        if not tasks or not assignments or any(s.outcome != "pending" for s in items(view, Status)):
            return []
        assignment = assignments[-1]
        if any(c.round == assignment.round for c in items(view, Candidate)):
            return []
        return propose("submit", Candidate(worker=view.actor_id, round=assignment.round,
            slots=schedule(tasks[-1], view.actor_id, assignment.repair),
            explanation="Propagated successor deadlines" if assignment.repair else view.actor_id), context)


class Critic:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        tasks, bundles = items(view, Task), items(view, ReviewBundle)
        if not tasks or not bundles or any(s.outcome != "pending" for s in items(view, Status)):
            return []
        bundle = bundles[-1]
        if any(r.round == bundle.round for r in items(view, Review)):
            return []
        jobs = {j.job_id: j for j in tasks[-1].jobs}
        assessments = []
        for candidate in bundle.candidates:
            late = tuple(f"Deadline risk: {s.job_id}" for s in candidate.slots
                         if s.job_id in jobs and s.start + jobs[s.job_id].duration > jobs[s.job_id].deadline)
            # Deliberately a limited rubric, not the independent feasibility oracle.
            assessments.append(Assessment(worker=candidate.worker, rating=max(0, 100 - 20 * len(late)), findings=late))
        return propose("review", Review(round=bundle.round, assessments=tuple(assessments)), context)


class Coordinator:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        statuses, configs = items(view, Status), items(view, Config)
        if not statuses or not configs:
            return []
        status, cfg = statuses[-1], configs[-1]
        if status.outcome != "pending":
            return []
        if status.phase == "ready":
            return propose("assign", Assignment(round=1), context)
        if status.phase == "submitted" and cfg.critic:
            return propose("request_review", RequestReview(round=status.round), context)
        if status.phase == ("reviewed" if cfg.critic else "submitted"):
            candidates = [c for c in items(view, Candidate) if c.round == status.round]
            task = items(view, Task)[-1]
            durations = {j.job_id: j.duration for j in task.jobs}
            reviews = [r for r in items(view, Review) if r.round == status.round]
            ratings = {a.worker: a.rating for a in reviews[-1].assessments} if reviews else {}
            selected = min(candidates, key=lambda c: (-ratings.get(c.worker, 0),
                max((s.start + durations.get(s.job_id, 0) for s in c.slots), default=0), c.worker))
            return propose("evaluate", Select(worker=selected.worker, round=selected.round,
                reason="Highest critic rating, then shortest submitted makespan, then worker ID."
                if cfg.critic else "Shortest submitted makespan, then worker ID; feasibility not yet verified."), context)
        if status.phase == "evaluated":
            checked = items(view, Checked)[-1]
            if checked.result.feasible:
                return propose("finish", Finish(outcome="successful"), context)
            if status.round < cfg.max_rounds:
                return propose("assign", Assignment(round=status.round + 1, repair=True), context)
            return propose("finish", Finish(outcome="unsuccessful"), context)
        return []


class Idle:
    def decide(self, view: AgentView, context: DecisionContext) -> list[Proposal]:
        return []
