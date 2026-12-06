"""Pure projections of recorded scheduling evidence."""
import json
from dataclasses import asdict
from html import escape
from typing import Any

from quorum.core.metrics import RoundMetric
from quorum.core.presentation import (
    EventSection,
    EventSummary,
    MetricDescription,
    ScenarioPresentation,
    StateFact,
)
from quorum.packs.cooperative.protocol import State


def presentation() -> ScenarioPresentation:
    return ScenarioPresentation(title="Cooperative scheduling",
        question="Did independent workers and review produce a feasible schedule?",
        headline_metric="time_to_solution_us", state_history_label="Cooperative workflow",
        analysis_label="Candidates & evaluations", dimension_label="Round",
        show_routine_by_default=False,
        featured_series=("cooperative.remaining_violations", "cooperative.best_feasible_makespan"),
        metric_series={"remaining_violations": "cooperative.remaining_violations",
                       "time_to_solution_us": "cooperative.time_to_solution_us"},
        metrics=tuple(MetricDescription(key=key, label=label, units=units, scope="Full run",
            description=description) for key, label, units, description in (
            ("successful", "Verified success", "boolean", "1 only when the selected schedule passed evaluation and was finalized."),
            ("time_to_solution_us", "Time to first verified solution", "simulation µs", "Elapsed simulation time from task start to the first feasible independent evaluation. Missing means no verified solution; not zero or wall-clock runtime."),
            ("time_to_finish_us", "Time to finish", "simulation µs", "Elapsed simulation time to finalization or exhaustion, whether successful or not."),
            ("remaining_violations", "Latest candidate violations", "violations", "Violations in the last independently evaluated candidate. Missing before evaluation; not a percentage or proof of optimality."),
            ("makespan", "Selected completion time", "task time units", "Last evaluated candidate's completion time; check feasibility separately."),
            ("actions", "Accepted actions", "actions", "Includes assignments, submissions, reviews, evaluation and finalization."),
            ("evaluations", "Evaluation attempts", "evaluations", "Independent checks of selected candidates."),
            ("revisions", "Revision rounds", "rounds", "Rounds after the initial submissions."))))


def event_summary(kind: str, payload: dict[str, Any]) -> EventSummary | None:
    if not kind.startswith("cooperative."):
        return None
    raw_name = kind.split(".", 1)[1]
    name = {"Assignment": "assign", "Candidate": "submit", "ReviewBundle": "request_review",
            "Review": "review", "Checked": "checked", "Status": "progress"}.get(raw_name, raw_name)
    labels = {"assign": "Assign scheduling strategies", "Assignment": "Worker assignment",
        "submit": "Submit candidate schedule", "Candidate": "Candidate schedule",
        "request_review": "Request independent critique", "ReviewBundle": "Original candidates for review",
        "review": "Review candidate schedules", "Review": "Critic assessment",
        "evaluate": "Evaluate selected candidate", "Checked": "Independent evaluation result",
        "checked": "Independent evaluation result",
        "finish": "Finalize selected solution", "progress": "Workflow progress", "Status": "Workflow status",
        "Task": "Scheduling task", "Config": "Coordinator rules", "signal": "Lifecycle signal"}
    fields = {key.replace("_", " ").capitalize(): str(payload[key])
              for key in ("worker", "round", "phase", "outcome", "actions", "repair", "explanation", "reason") if key in payload}
    lines = []
    sections = []
    participants = []
    round_number = payload.get("round")
    if payload.get("worker"):
        participants.extend([payload["worker"], "coordinator"])
    if name in {"assign", "request_review", "evaluate", "finish"}:
        participants.append("coordinator")
    if name in {"request_review", "review"}:
        participants.extend(["coordinator", "critic"])
    for slot in payload.get("slots", {}).get("tuple", []):
        value = slot.get("fields", {})
        lines.append(f"{value.get('job_id')}: starts at {value.get('start')}")
    if "result" in payload:
        result = payload["result"].get("fields", {})
        violations = result.get("violations", {}).get("tuple", [])
        candidate = payload.get("candidate", {}).get("fields", {})
        round_number = candidate.get("round")
        fields["Candidate"] = f"{candidate.get('worker')} · round {round_number}"
        participants.extend(["coordinator", candidate.get("worker", "")])
        fields["Feasible"] = str(not violations)
        fields["Schedule completion time"] = f"{result.get('makespan')} task units"
        fields["Violations"] = str(len(violations))
        lines.extend(violations)
        sections.append(EventSection(title="What this establishes", items=(
            "All scheduling constraints passed. This establishes feasibility, not global optimality." if not violations
            else "This candidate failed. The coordinator may request a revision; failure does not prove the task impossible.",)))
    for encoded in payload.get("assessments", {}).get("tuple", []):
        assessment = encoded["fields"]
        lines.append(f"{assessment['worker']}: critic rating {assessment['rating']}/100")
        lines.extend(assessment["findings"]["tuple"])
        participants.append(assessment["worker"])
    if name == "submit":
        sections.append(EventSection(title="How the candidate was produced", items=(str(payload.get("explanation", "Not recorded")),
            "A submitted schedule is not a verified solution. Follow its independent evaluation.")))
    if name == "review":
        lines.append(str(payload.get("recommendation", "")))
        sections.append(EventSection(title="Critic scope", items=("Ratings use a limited deadline-risk rubric. The independent evaluator checks all constraints.",)))
    categories = {"assign": "Planning", "request_review": "Planning", "submit": "Candidates",
                  "review": "Review", "evaluate": "Selection", "checked": "Evaluation", "finish": "Completion"}
    analysis = raw_name in {"submit", "review", "evaluate", "checked", "finish"}
    return EventSummary(title=labels.get(name, name), fields=fields, items=tuple(lines),
        sections=tuple(sections), category=categories.get(name, "Workflow"),
        routine=name == "progress" or raw_name[0].isupper(),
        participants=tuple(sorted(set(participants) - {""})), analysis=analysis,
        dimension=f"Round {round_number}" if round_number is not None else "",
        task_round=f"Task round {round_number}" if raw_name == "assign" else None,
        priority=20 if name == "checked" else 10 if analysis else 0,
        scope="Recorded researcher evidence; participant involvement does not imply visibility")


def round_metrics(state: State) -> tuple[RoundMetric, ...]:
    last = state.evaluations[-1].result if state.evaluations else None
    feasible = [e.result.makespan for e in state.evaluations if e.result.feasible and e.result.makespan is not None]
    values = (
        ("remaining_violations", "Latest candidate violations", "violations", len(last.violations) if last else None,
         "Count from the latest independent evaluation; can rise after a worse candidate.", "No candidate evaluated yet"),
        ("best_feasible_makespan", "Best verified schedule completion time", "task time units", min(feasible) if feasible else None,
         "Best completion time among independently verified feasible candidates; lower is better.", "No feasible candidate verified"),
        ("time_to_solution_us", "Time to first verified solution", "simulation µs",
         state.first_solution_at_us - state.started_at_us if state.first_solution_at_us is not None else None,
         "Exact evaluation timestamp minus task start; remains missing until a feasible result exists.", "No feasible candidate verified"),
    )
    return tuple(RoundMetric(key=f"cooperative.{key}", label=label, units=units, value=value,
        description=description, explanation=f"Recorded before the next decision; task round {state.round}, phase {state.phase}.",
        missing_reason=missing if value is None else None) for key, label, units, value, description, missing in values)


def state_facts(snapshot: dict[str, Any]) -> list[StateFact]:
    domain = snapshot.get("fields", {}).get("state", {})
    if domain.get("type") != "quorum.packs.cooperative.protocol.State" or domain.get("version") not in {1, 2}:
        return []
    state = domain["fields"]
    facts = [StateFact(key=k, label=k.capitalize(), value=str(state[k]))
             for k in ("phase", "round", "actions", "outcome")]
    for encoded in state["candidates"]["tuple"]:
        c = encoded["fields"]
        facts.append(StateFact(key=f"{c['worker']}:{c['round']}", label="Submitted candidate",
            subject=c["worker"], value=f"Round {c['round']} · {c['explanation']}"))
    return facts


def artifacts(state: State) -> dict[str, str]:
    """Self-contained report with accessible timelines; no recomputation of evaluations."""
    jobs = {j.job_id: j for j in state.task.jobs}
    rows = "".join(f"<tr><th>{escape(j.job_id)}</th><td>{j.duration}</td><td>{j.demand}</td>"
        f"<td>{escape(', '.join(j.dependencies) or 'None')}</td><td>{j.deadline}</td></tr>" for j in state.task.jobs)
    sections = []
    horizon = max((s.start + jobs[s.job_id].duration for c in state.candidates for s in c.slots
                   if s.job_id in jobs and s.start >= 0), default=1)
    for candidate in state.candidates:
        checks = [e for e in state.evaluations if e.candidate == candidate]
        review = [a for r in state.reviews if r.round == candidate.round
                  for a in r.assessments if a.worker == candidate.worker]
        valid_slots = [s for s in candidate.slots if s.job_id in jobs and s.start >= 0]
        bars = "".join(f'<div class="job"><span>{escape(s.job_id)}</span><div class="track">'
            f'<div class="bar" style="margin-left:{100*s.start/horizon:.3f}%;width:{100*jobs[s.job_id].duration/horizon:.3f}%">'
            f'{s.start}–{s.start + jobs[s.job_id].duration}</div></div></div>' for s in valid_slots)
        result = ("Feasible" if checks[-1].result.feasible else "Rejected: " + "; ".join(checks[-1].result.violations)) if checks else "Not selected for independent evaluation"
        critique = "; ".join(f"Rating {a.rating}/100: " + (", ".join(a.findings) or "No deadline risks found") for a in review) or "No critic review"
        status = "feasible" if checks and checks[-1].result.feasible else "rejected" if checks else "unevaluated"
        sections.append(f'<section data-worker="{escape(candidate.worker, quote=True)}" data-round="{candidate.round}" data-status="{status}"><h2>{escape(candidate.worker)} · round {candidate.round}</h2>'
            f'<p>{escape(candidate.explanation)}</p><p class="evaluation">{escape(result)}</p>'
            f'<p>{escape(critique)}</p><div aria-label="Schedule timeline">{bars}</div>'
            f'<p>Task time: 0–{horizon}. Bar labels show exact start and finish.</p></section>')
    solved = f"{state.first_solution_at_us - state.started_at_us} simulation µs" if state.first_solution_at_us is not None else "Not observed"
    workers = ''.join(f'<option>{escape(w)}</option>' for w in state.config.workers)
    rounds = ''.join(f'<option>{r}</option>' for r in range(1, state.round + 1))
    filters = f'''<div class="filters"><label>Worker <select id="worker"><option value="">All workers</option>{workers}</select></label>
<label>Round <select id="round"><option value="">All rounds</option>{rounds}</select></label>
<label>Evaluation <select id="status"><option value="">All evaluations</option><option value="feasible">Feasible</option><option value="rejected">Rejected</option><option value="unevaluated">Not evaluated</option></select></label>
<button id="reset">Reset filters</button><p id="matches" aria-live="polite"></p></div>'''
    script = '''<script>
const controls=['worker','round','status'].map(id=>document.getElementById(id));
function filter(){let count=0;document.querySelectorAll('section[data-worker]').forEach(card=>{
card.hidden=controls.some(control=>control.value&&card.dataset[control.id]!==control.value);if(!card.hidden)count++;});
document.getElementById('matches').textContent=count+' candidates shown. Summary metrics remain full-run.';}
controls.forEach(control=>control.addEventListener('change',filter));
document.getElementById('reset').onclick=()=>{controls.forEach(control=>control.value='');filter();};filter();
</script>'''
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Cooperative scheduling</title>
<style>body{{font:16px system-ui;margin:0;background:#f5f7fa;color:#172334}}main{{max-width:1000px;margin:auto;padding:24px}}
section{{background:white;padding:20px;margin:20px 0;border:1px solid #d5deeb;border-radius:10px}}table{{width:100%;border-collapse:collapse}}
th,td{{padding:8px;text-align:left;border-bottom:1px solid #ddd}}.table{{overflow:auto}}.job{{display:flex;gap:12px;margin:12px 0}}
.job>span{{width:36px;flex-shrink:0}}.track{{flex:1;background:#e8eef5;min-width:0}}.bar{{box-sizing:border-box;background:#245ca6;color:white;padding:4px 0;text-align:center;font-size:12px}}
.evaluation{{font-weight:650}}h1{{font-size:30px}}.filters{{position:sticky;top:0;background:#f5f7fa;padding:12px;z-index:1;border:1px solid #ccd6e2}}select,button{{font:inherit;padding:6px;max-width:100%}}.filters label{{display:inline-block;margin:6px}}@media(max-width:500px){{main{{padding:12px}}section{{padding:12px}}}}</style></head>
<body><main><h1>Cooperative scheduling</h1><p>Task: {escape(state.task.name)} · Outcome: <strong>{escape(state.outcome)}</strong></p>
<p>{state.round} rounds · {state.actions} accepted actions · {len(state.evaluations)} independent evaluations</p>
<p><strong>Time to first verified solution: {solved}</strong>. This measures the agents' search in simulation time, not schedule duration or wall-clock runtime.</p>
<p>Capacity: {state.task.capacity}. Minimize completion time while satisfying every dependency, resource limit and deadline.</p>
<div class="table"><table><thead><tr><th>Job</th><th>Duration</th><th>Demand</th><th>Dependencies</th><th>Deadline</th></tr></thead><tbody>{rows}</tbody></table></div>
{filters}{''.join(sections)}<p>All schedule bars use the same task-time scale. Critic ratings are advisory. Only independent evaluation establishes feasibility. An unsuccessful run does not prove infeasibility.</p>
</main>{script}</body></html>'''
    return {"cooperative.json": json.dumps(asdict(state), indent=2, sort_keys=True) + "\n",
            "cooperative.html": html}
