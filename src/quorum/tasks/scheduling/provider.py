"""Scheduling semantics; no framework runner or shared renderer modifications."""
import json
from dataclasses import asdict, dataclass
from html import escape
from pathlib import Path
from typing import Any, cast

from quorum.core.config import RunConfig
from quorum.core.contracts import Record
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import RunExecutor
from quorum.core.metrics import RoundMetric
from quorum.core.presentation import EventSummary, MetricDescription, PanelDescription
from quorum.core.research_presentation import ViewDefinition
from quorum.packs.cooperative.runtime.plugin import CooperativeTaskPlugin
from quorum.packs.cooperative.runtime.records import Assessment, Metrics, State, Submission, Verdict
from quorum.packs.cooperative.runtime.task import TaskProvider
from quorum.tasks.scheduling.evaluation import Evaluation, evaluate
from quorum.tasks.scheduling.explanations import violation_text
from quorum.tasks.scheduling.strategies import schedule
from quorum.tasks.scheduling.task import Job, Slot, Task, fixture


@dataclass(frozen=True, kw_only=True)
class Schedule(Record):
    slots: tuple[Slot, ...]


@dataclass(frozen=True, kw_only=True)
class SchedulingMetrics(Metrics):
    makespan: int | None
    remaining_violations: int | None


class SchedulingTask(TaskProvider):
    title = "Cooperative scheduling"
    workers = ("earliest", "critical", "shortest")
    records = (Job, Slot, Task, Schedule, Evaluation, SchedulingMetrics)

    def defaults(self) -> dict[str, Any]:
        return {"fixture": "revision"}

    def configure(self, params: dict[str, Any]) -> Record:
        if set(params) - {"fixture"}:
            raise ValueError("unknown scheduling setting")
        return fixture(params.get("fixture", "revision"))

    def validate_submission(self, task: Record, content: Record) -> None:
        if type(task) is not Task or type(content) is not Schedule:
            raise ValueError("expected scheduling task and schedule")

    def evaluate(self, task: Record, content: Record) -> Verdict:
        self.validate_submission(task, content)
        result = evaluate(cast(Task, task), cast(Schedule, content).slots)
        return Verdict(accepted=result.feasible, findings=tuple(violation_text(v) for v in result.violations), evidence=result,
                       evaluator="scheduling.constraints.v1")

    def propose(self, task: Record, worker: str, round: int) -> tuple[Record, str]:
        return Schedule(slots=schedule(cast(Task, task), worker, round > 1)), (
            "Schedule prerequisite jobs earlier so dependent jobs can meet their deadlines." if round > 1 else {
                "earliest": "Prioritize available jobs with the earliest deadlines.",
                "critical": "Prioritize available jobs with the longest remaining dependency path.",
                "shortest": "Prioritize available jobs with the shortest duration."}[worker])

    def assess(self, task: Record, submission: Submission) -> Assessment:
        jobs = {j.job_id: j for j in cast(Task, task).jobs}
        late = tuple(f"Job {s.job_id} would finish after its deadline in this proposal." for s in cast(Schedule, submission.content).slots
                     if s.job_id in jobs and s.start + jobs[s.job_id].duration > jobs[s.job_id].deadline)
        return Assessment(submission_id=submission.id, rating=max(0, 100 - 20 * len(late)), findings=late)

    def choose(self, task: Record, submissions: tuple[Submission, ...],
               assessments: tuple[Assessment, ...]) -> tuple[str, str]:
        durations = {j.job_id: j.duration for j in cast(Task, task).jobs}
        ratings = {a.submission_id: a.rating for a in assessments}
        selected = min(submissions, key=lambda s: (-ratings.get(s.id, 0),
            max((slot.start + durations.get(slot.job_id, 0) for slot in cast(Schedule, s.content).slots), default=0), s.author))
        return selected.id, "Highest recorded review rating, then earliest proposed completion time, then worker ID. Feasibility requires evaluation."

    def event_summary(self, kind: str, payload: dict[str, Any]) -> EventSummary | None:
        if kind not in {"cooperation.submit", "cooperation.Submission"}:
            return None
        slots = payload.get("content", {}).get("fields", {}).get("slots", {}).get("tuple", [])
        return EventSummary(title="Proposed schedule", fields={"What happened":
            f"{payload.get('author', 'A worker')} proposed {len(slots)} scheduled jobs. Feasibility is checked separately."},
            items=tuple(f"{s['fields']['job_id']}: starts at task time {s['fields']['start']}" for s in slots))

    def artifacts(self, state: State) -> dict[str, str]:
        task = cast(Task, state.setup.task)
        rows = []
        for s in state.submissions:
            checks = [e for e in state.evaluations if e.submission_id == s.id]
            result = cast(Evaluation, checks[-1].verdict.evidence) if checks else None
            rows.append({"id": s.id, "worker": s.author, "round": s.round,
                "slots": asdict(cast(Schedule, s.content))["slots"],
                "feasible": result.feasible if result else None,
                "makespan": result.makespan if result else None,
                "violations": list(result.violations) if result else None})
        data = {"task": asdict(task), "outcome": state.outcome, "candidates": rows}
        durations = {j.job_id: j.duration for j in task.jobs}
        horizon = max((slot["start"] + durations.get(slot["job_id"], 0) for r in rows for slot in r["slots"]), default=1)
        html = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                '<title>Scheduling results</title><style>body{font:16px system-ui;max-width:1000px;margin:auto;padding:20px}'
                'section{border:1px solid #ccd6e2;padding:16px;margin:16px 0}.track{background:#eef2f7;height:12px}'
                '.bar{background:#245ca6;height:12px}p{overflow-wrap:anywhere}</style><h1>Scheduling results</h1>')
        html += f'<p>Outcome: {escape(state.outcome)}. Unevaluated proposals are not verified solutions.</p>'
        html += '<p>All schedule bars use the same task-time scale. Critic ratings are advisory; task evaluation establishes feasibility, not optimality.</p>'
        for row in rows:
            status = "Accepted" if row["feasible"] else "Rejected" if row["feasible"] is False else "Not evaluated"
            html += f'<section><h2>{escape(str(row["id"]))}</h2><p>{status}</p>'
            for slot in row["slots"]:
                start, duration = slot["start"], durations.get(slot["job_id"], 0)
                html += (f'<p>{escape(slot["job_id"])}: {start}–{start + duration}</p><div class="track">'
                         f'<div class="bar" style="margin-left:{100 * start / max(1,horizon):.3f}%;width:{100 * duration / max(1,horizon):.3f}%"></div></div>')
            html += ''.join(f'<p>{escape(violation_text(v))}</p>' for v in row["violations"] or []) + '</section>'
        panel_rows = [{"id": r["id"], "title": f"{r['worker']} · task round {r['round']}",
            "status": "Passed task checks" if r["feasible"] else "Failed task checks" if r["feasible"] is False else "Not evaluated",
            "description": "Each job must meet its deadline and dependencies without exceeding the shared resource capacity. Passing establishes feasibility, not optimality.",
            "fields": {"Worker": r["worker"], "Task round": r["round"], "Schedule completion time":
                f"{r['makespan']} task-time units" if r["makespan"] is not None else "No evaluated completion time"},
            "items": [violation_text(v) for v in r["violations"] or []],
            "scale_end": max(1, horizon), "slots": [{**slot, "duration": durations.get(slot["job_id"], 0)}
                                                       for slot in r["slots"]]} for r in rows]
        task_rows = [{"title": f"Job {j.job_id}", "description": f"Shared resource capacity: {task.capacity} units.",
            "fields": {"Duration": f"{j.duration} task-time units", "Resource demand": j.demand,
                       "Must finish by": f"task time {j.deadline}", "Must wait for": ", ".join(j.dependencies) or "No prerequisites"}} for j in task.jobs]
        return {"scheduling.json": json.dumps(data, indent=2) + "\n", "scheduling.html": html,
                "scheduling.panels.v1.json": json.dumps({"schema_version": 1, "rows": panel_rows}),
                "scheduling.task.v1.json": json.dumps({"schema_version": 1, "rows": task_rows})}

    def panels(self) -> tuple[PanelDescription, ...]:
        return (PanelDescription(key="scheduling.schedules", label="Schedules & constraints",
            artifact="scheduling.panels.v1.json", viewer="schedule"),
            PanelDescription(key="scheduling.task", label="Task requirements", artifact="scheduling.task.v1.json"))

    def research_view(self, config: dict[str, Any]) -> ViewDefinition:
        return ViewDefinition(question="Did the agents produce a feasible schedule, and when would the work finish?", primary_metric="successful", context_metrics=("remaining_violations", "makespan", "evaluations", "revisions"), limitations=("The latest evaluated schedule may be infeasible; feasibility is not proof of optimality.",))

    def metrics(self) -> tuple[MetricDescription, ...]:
        return (MetricDescription(key="makespan", label="Evaluated schedule completion time", units="task-time units",
            scope="Full run", description="Completion time of the last evaluated schedule. Check feasibility separately; missing before evaluation."),
            MetricDescription(key="remaining_violations", label="Latest schedule constraint failures", units="violations",
            scope="Full run", description="Constraint failures in the last evaluated schedule; missing before evaluation."))

    def final_metrics(self, state: State, shared: Metrics) -> Record:
        last = cast(Evaluation, state.evaluations[-1].verdict.evidence) if state.evaluations else None
        return SchedulingMetrics(**asdict(shared), makespan=last.makespan if last else None,
                                 remaining_violations=len(last.violations) if last else None)

    def round_metrics(self, state: State) -> tuple[RoundMetric, ...]:
        last = cast(Evaluation, state.evaluations[-1].verdict.evidence) if state.evaluations else None
        feasible = [cast(Evaluation, e.verdict.evidence).makespan for e in state.evaluations if e.verdict.accepted]
        makespans = [v for v in feasible if v is not None]
        return tuple(RoundMetric(key=f"scheduling.{key}", label=label, units=units, value=value,
            missing_reason="No matching evaluation recorded" if value is None else None,
            description=description, explanation=f"Recorded before the next decision in task round {state.round}.")
            for key, label, units, value, description in (
                ("violations", "Latest scheduling violations", "violations", len(last.violations) if last else None,
                 "Violations in the latest evaluated schedule; can increase."),
                ("makespan", "Best verified schedule", "task time units", min(makespans) if makespans else None,
                 "Lowest makespan among evaluated feasible schedules, not proof of optimality.")))


class SchedulingPlugin(CooperativeTaskPlugin):
    provider_type = SchedulingTask

    def arms(self, config: RunConfig) -> list[ArmSpec]:
        from quorum.tasks.scheduling.experiments import arms
        return arms()

    def analyze(self, name: str, config: RunConfig, output: Path, execute: RunExecutor) -> Path:
        if name != "baselines":
            return super().analyze(name, config, output, execute)
        from quorum.tasks.scheduling.experiments import analyze
        return analyze(self.resolve(config), output, execute)
