"""Task-independent projections of recorded cooperation evidence."""
from typing import Any

from quorum.core.metrics import RoundMetric
from quorum.core.presentation import (
    EventSection,
    EventSummary,
    MetricDescription,
    ScenarioPresentation,
    StateFact,
)
from quorum.packs.cooperative.runtime.records import State


def presentation(title: str) -> ScenarioPresentation:
    descriptions = (
        ("successful", "Verified success", "boolean", "Finalized with a task evaluation that accepted the selected result."),
        ("actions", "Accepted workflow actions", "actions", "Authenticated actions committed by the workflow."),
        ("submissions", "Submitted versions", "submissions", "Worker proposals and coordinator syntheses; not a quality score."),
        ("reviews", "Recorded reviews", "reviews", "Advisory critic reviews; not authoritative evaluations."),
        ("evaluations", "Task evaluations", "evaluations", "Recorded checks of selected submission versions."),
        ("revisions", "Revision rounds", "rounds", "Task rounds after the first assignment."),
        ("time_to_solution_us", "Time to first verified result", "simulation µs", "Task start to first passing task evaluation. Missing until a result passes."),
        ("time_to_finish_us", "Time to finish", "simulation µs", "Task start to termination, irrespective of task success."),
    )
    return ScenarioPresentation(title=title, question="What did the agents produce, and what evidence supports the outcome?",
        analysis_label="Submissions & evaluations", state_history_label="Cooperative workflow",
        headline_metric="time_to_solution_us", show_routine_by_default=False,
        metrics=tuple(MetricDescription(key=k, label=label, units=u, description=d, scope="Full run") for k, label, u, d in descriptions),
        featured_series=("cooperation.submissions", "cooperation.evaluations"))


def summary(kind: str, payload: dict[str, Any]) -> EventSummary | None:
    if not kind.startswith("cooperation."):
        return None
    raw = kind.split(".", 1)[1]
    name = {"Submission": "submit", "Assignment": "assign", "Bundle": "request_review",
            "Review": "review", "Evaluation": "evaluated", "Status": "progress"}.get(raw, raw)
    round = payload.get("round")
    author = payload.get("author", "A worker")
    labels = {"assign": "Assign work", "submit": "Submit a result", "synthesize": "Combine submitted results",
        "request_review": "Request review", "review": "Review submitted results", "select": "Select a result for evaluation",
        "evaluated": "Task evaluation", "finish": "Finish cooperation", "progress": "Workflow status",
        "Setup": "Task and collaboration rules", "signal": "Workflow lifecycle"}
    descriptions = {
        "assign": f"The coordinator assigned task round {round}. Workers will submit independently.",
        "submit": f"{author} submitted version {payload.get('id', '(unrecorded)')}. Submission alone does not establish correctness.",
        "synthesize": f"The coordinator combined earlier results into version {payload.get('id')}. The new version requires its own evaluation.",
        "request_review": "The coordinator shared the submitted versions with the critic for an advisory review.",
        "review": "The critic assessed the submitted versions. Review ratings do not replace task evaluation.",
        "select": f"The coordinator selected {payload.get('submission_id')} for independent task evaluation.",
        "Setup": "The task brief and collaboration settings were shared with the configured participants.",
        "progress": {"ready": "The task is ready for the coordinator to assign work.",
            "working": "Workers are preparing their results; not all submissions have arrived.",
            "submitted": "All workers have submitted a result for this task round.",
            "reviewing": "The submitted results are waiting for critic review.",
            "reviewed": "Critic review is complete; the coordinator can select or combine the results.",
            "evaluated": "Task checks are recorded; the coordinator can finish or request a revision.",
            "finished": "The workflow has ended. Check its recorded task outcome."}.get(payload.get("phase", ""), "Workflow status was recorded."),
        "finish": f"The coordinator ended the workflow: {payload.get('outcome', 'not recorded')}. An unsuccessful search does not establish impossibility.",
        "signal": f"System lifecycle signal: {payload.get('name', 'not recorded')}.",
    }
    verdict = payload.get("verdict", {}).get("fields", {})
    if name == "evaluated":
        descriptions[name] = ("The independent task checks "
            f"{'accepted' if verdict.get('accepted') is True else 'rejected' if verdict.get('accepted') is False else 'has no recorded verdict for'} "
            f"submission {payload.get('submission_id')}. Acceptance is limited to this evaluator's checks.")
    fields = {"What happened": descriptions.get(name, "Recorded cooperative workflow event.")}
    for key in ("round", "explanation", "reason", "submission_id"):
        if key in payload:
            fields[key.replace("_", " ").capitalize()] = str(payload[key])
    parents = payload.get("parents", {}).get("tuple", [])
    if parents:
        fields["Derived from"] = ", ".join(parents)
    sections = []
    findings = verdict.get("findings", {}).get("tuple", [])
    if findings:
        sections.append(EventSection(title="Recorded evaluation findings", items=tuple(findings)))
    for encoded in payload.get("assessments", {}).get("tuple", []):
        item = encoded["fields"]
        sections.append(EventSection(title=item["submission_id"], fields={"Advisory rating": str(item["rating"])},
            items=tuple(item.get("findings", {}).get("tuple", []))))
    analysis = name in {"submit", "synthesize", "review", "select", "evaluated", "finish"} and not raw[:1].isupper()
    return EventSummary(title=labels.get(name, name), fields=fields, sections=tuple(sections),
        category={"assign": "Planning", "submit": "Submissions", "synthesize": "Synthesis", "review": "Review",
            "select": "Selection", "evaluated": "Evaluation", "finish": "Completion"}.get(name, "Workflow"),
        participants=(author,) if "author" in payload else (), analysis=analysis,
        routine=raw[:1].isupper() or name == "progress", priority=20 if name == "evaluated" else 10 if analysis else 0,
        dimension=f"Round {round}" if round is not None else "",
        task_round=f"Task round {round}" if raw == "assign" else None)


def state_facts(snapshot: dict[str, Any]) -> list[StateFact]:
    encoded = snapshot.get("fields", {}).get("state", {})
    if encoded.get("type") != "quorum.packs.cooperative.runtime.records.State" or encoded.get("version") != 1:
        return []
    state = encoded["fields"]
    result = [StateFact(key=k, label=k.capitalize(), value=str(state[k])) for k in ("phase", "round", "actions", "outcome")]
    for encoded_submission in state["submissions"]["tuple"]:
        submission = encoded_submission["fields"]
        parents = submission["parents"]["tuple"]
        result.append(StateFact(key=submission["id"], label="Submitted version", subject=submission["author"],
            value=f"Round {submission['round']}: {submission['explanation']}" + (f"; derived from {', '.join(parents)}" if parents else "")))
    return result


def round_metrics(state: State) -> tuple[RoundMetric, ...]:
    values = {"submissions": len(state.submissions), "evaluations": len(state.evaluations), "reviews": len(state.reviews)}
    return tuple(RoundMetric(key=f"cooperation.{key}", label=key.capitalize(), units=key, value=value,
        description=f"Cumulative recorded {key}; not a quality score.",
        explanation=f"Before the next decision in task round {state.round}.") for key, value in values.items())
