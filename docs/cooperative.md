# Deterministic cooperative scheduling

This page describes the legacy `cooperative` entry point. For the separated,
task-independent runtime and new scheduling/coding extensions, see
[Cooperative task extensions](cooperative-extensions.md).

The `cooperative` pack gives one coordinator, three workers and a critic a small
resource-constrained job scheduling task. Workers use earliest-deadline,
longest-remaining-path and shortest-job priority rules. They submit complete
alternatives, not independent subtasks. The coordinator selects a candidate;
it does not splice incompatible schedules together.

## Run

From the repository root, after `uv sync --all-extras`:

```powershell
uv run quorum run --config configs/cooperative.yaml --output runs/cooperative-demo
uv run quorum replay --run runs/cooperative-demo
uv run quorum analyze --analysis baselines --config configs/cooperative.yaml --output runs/cooperative-baselines
```

Output directories must be new. Open `cooperative.html` inside a run for task
constraints, candidate timelines, critic ratings and independent evaluations.
`cooperative.json` contains all candidate versions, reviews and checks. Quorum's
recorded explorer also receives pack-owned action summaries, workflow facts and
metrics. The report includes researcher-visible evidence across all spaces;
individual agents receive only their permitted views.

## Workflow and guarantees

Assignment → independent submissions → original-candidate review → selection →
independent evaluation → finish or bounded revision. The critic has a deliberately
limited deadline-risk rubric. Its rating never establishes success. The evaluator
checks exactly-once job coverage, starts, dependencies, deadlines and concurrent
resource consumption using half-open execution intervals.

On revision workers propagate urgent successor deadlines back to prerequisite
jobs. This is a deterministic repair heuristic, not a general optimizer. Each
submission is identified by `(worker, round)`; reviews and evaluations preserve
the exact corresponding candidate. Agents have no hidden persistent policy state.

The common task brief is system-written. Worker channels are pairwise; review
contains coordinator/critic; evaluations are coordinator-only until explicitly
shared as revision feedback. All writes use role-validated scenario actions and
system publication. Direct `space.write` is disabled to prevent forged evidence.
Topology is persisted during configuration resolution and cannot be overridden
in this first version.

## Configuration

- `fixture`: `simple`, `priorities`, `revision`, or `infeasible`.
- `workers`: a nonempty subset of `earliest`, `critical`, `shortest`.
- `critic`: whether the critic participates (default true).
- `max_rounds`: 1–10 (default 2); includes the initial attempt.
- `max_actions`: 1–1000 (default 40); counts accepted domain actions.
- Engine horizon: hard deadline for missing/stalled agents. A timeout is scheduled
  one microsecond before the exclusive engine end. Engine event limits still apply.
- Actor policies: `coordinator`, `worker`, `critic`, or `idle` for failure testing.
  Actor identities must match the configured roles. Latency uses engine microseconds;
  schedule durations use separate abstract task-time units.

Task outcomes are `successful`, `unsuccessful`, or `budget_exhausted`. An engine
`completed` result only means execution completed; inspect task outcome separately.
An unsuccessful search does not establish infeasibility. A last feasible evaluation
without finalization is not reported as successful if the action/time budget ends.

## Comparisons and limitations

The baseline analysis records and compares all four fixtures under three
single-worker controls, the team without a critic, and the team with a critic.
Single-worker controls retain the coordinator/evaluator protocol. Round/action
ceilings and horizon are matched; actual overhead is reported, not equalized away.
Every underlying run can be replayed independently. Repeated seeds do not create
independent statistical evidence for these deterministic fixtures.

This milestone demonstrates coordination, isolation, review and reproducible
evaluation. It does not establish that teams outperform single agents, nor that
criticism helps. There are no live models, research tools, LangGraph integration,
arbitrary job inputs, agent suspend/resume, or branching support in this pack.

Validation evidence: [staged progress](cooperative-progress.md).

## Timeline and progress

The explorer defaults to recorded decision steps, with task-round groups and a
shared toggle for simulation time. The timeline combines its rail and event cards
in one view. Markers cover the current page (50 events); shared filters search the
entire selected range. Round buttons jump to exact recorded task-round boundaries.
Routine publication/routing records are hidden by default and remain available
through the routine-events filter. Exact timestamps remain in recorded evidence.

The progress chart shows the latest independently evaluated candidate's remaining constraint
violations, not an invented completion percentage. It can increase between
attempts. It is separate from the event rail. Missing evaluations are gaps, not zero. Charts also show best verified
schedule makespan. The candidate report supports worker, round and evaluation
filters and uses one task-time scale across candidates.

`time_to_solution_us` measures simulated elapsed time from engine start to the
first independently verified feasible schedule. `time_to_finish_us` measures
elapsed time to protocol termination. Neither is the schedule's `makespan`
(abstract task-time units) or execution wall-clock time. Unsolved search time is
missing, never zero; comparisons require matched latency and budget settings.

Terminal runs stop scheduling new decision ticks while queued messages drain.
Historical recordings retain their evidence, but exact replay requires their
original execution code. New timing metrics are not inferred for old recordings.
See the [analysis and performance audit](cooperative-analysis-audit.md).
