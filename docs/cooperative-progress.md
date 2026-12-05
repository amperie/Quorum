# Cooperative scheduling implementation

Scope: deterministic Milestone 1 only. Existing synchronous AgentPolicy contract;
no live models, external tools, or resumable agent runtime.

Stages: (1) task contract/fixtures, (2) evaluator, (3) workflow protocol,
(4) information spaces, (5) policies, (6) lifecycle/record/replay,
(7) presentation, (8) baselines and final end-to-end acceptance.

Each stage requires a correctness sweep, a distinct integration/adversarial sweep,
and focused integration/tests before advancement. Results below are actual gates.

## Stage 1

Implemented immutable integer-time jobs, tasks and schedule slots. Fixtures cover
dependencies, resource competition, infeasibility and revision. Success means a
complete feasible schedule; quality is minimum makespan among feasible candidates.
An unsuccessful search does not prove that the task is infeasible.

Correctness sweep: checked strict integer types, positive durations/demands,
uniqueness, dependency existence and cycle rejection. Integration/adversarial
sweep: codec round trips and invalid inputs; impossible capacity remains a valid
task. Adjusted revision fixture so local strategies can miss an urgent successor.
Gate: 9 task tests passed before evaluator work.

## Stage 2

Independent evaluator checks completeness, identity, start times, dependencies,
deadlines and resource capacity, using half-open time intervals. Correctness
sweep: exact deadlines and simultaneous end/start boundaries. Integration/
adversarial sweep: duplicate/unknown/missing jobs, invalid starts, and exhaustive
comparison against a discrete-time oracle over 343 schedules.

Gate: 17 tests passed (task and evaluator).

## Stage 3

Role-authenticated pure state transitions, versioned submissions/reviews,
independent evaluation and bounded rounds/actions. Correctness sweep checked
phase transitions and verified-success gate. Adversarial sweep exercised wrong
roles, stale/duplicate/spoofed submissions, premature selection/finish and budgets.
Gate: 25 tests passed, including protocol-to-evaluator integration.

## Stage 4

All policy observations come from real information spaces. Semantic actions are
authenticated by the pack before system publication; direct space.write is
intentionally denied, preventing forged task briefs, assignments and evaluations.
Correctness sweep: topology membership, full original review candidates, version
references. Integration/adversarial sweep: real engine publications and snapshot
codec round trips; pairwise isolation and raw-write denial.

Gate: 27 tests passed.

## Stage 5

Stateless coordinator, three scheduling heuristics and limited deadline-risk
critic use delivered records only. Repair propagates successor deadlines.
Correctness sweep: checked dependency-ready selection, resource occupancy and
repair. Integration/adversarial sweep: all four fixtures with/without critic,
real engine runs and repeatable hashes. Fixed a test that incorrectly assumed
different heuristics must differ on every input; a discriminating fixture now
checks their differences. Gate: 39 tests passed.

## Stage 6

Installed pack, resolved topology/config, timeout and replay integration. Engine
completion is distinct from task success. Missing agents terminate at the horizon;
successful tasks remain successful when the later timeout command is rejected.

Correctness sweep: checked resolved defaults, horizon offset, role policies, and
deterministic model-call refusal. Integration/adversarial sweep: installed-plugin
record/replay, overwrite refusal, missing coordinator/worker/critic, action limits,
short/nonzero-start horizons, forbidden direct writes, and actual frozen-view
membership/timing. Gate: 51 tests passed; affected Ruff and strict mypy passed.
Sandbox temporary-directory/cache errors required approved outside-sandbox runs.
Refreshed editable package registration and restored all optional dependencies.

## Stage 7

Pack presentation describes events, candidate history, independent results and
metrics. Self-contained HTML timelines and JSON evidence are recorded artifacts;
reports explicitly distinguish advisory ratings, unevaluated candidates and
verified outcomes. No shared frontend bundle changes.

Correctness sweep: reports read stored results without rerunning the evaluator;
task-time units remain distinct from simulation microseconds. Integration/
adversarial sweep: service event projection, unknown/unevaluated candidate labels,
exact replay of generated artifacts, and Chromium desktop/mobile overflow checks.
Gate: 53 tests passed, including browser; affected Ruff and strict mypy passed.

## Stage 8

Five comparison arms, four fixtures, inspectable baseline output, CLI subprocess
run/replay/tamper rejection, and file-storage ingestion/replay acceptance tests.
Correctness sweep: checked baseline override isolation, matched task/round/action
ceilings, explicit single-worker coordinator overhead, feasibility-qualified
makespan comparisons, and consistency of candidate/review/evaluation versions.
Integration/adversarial sweep: all 20 run/replay pairs, fresh-process CLI discovery,
artifact tamper refusal, file-backend ingestion/replay, permission-spoofing,
missing actors, budget limits and desktop/mobile report rendering. No unresolved
correctness defect was found. The final screenshot was visually inspected.

## Final acceptance — 2026-12-05

After an interrupted validation session, reran the complete selected gate with
durable JUnit output (rather than claiming results from lost process sessions):

```powershell
.venv/Scripts/python.exe -m pytest tests/cooperative tests/core tests/test_presentation.py tests/test_engine_backend_replay.py --ignore=tests/core/test_space_storage.py --junitxml=data/cooperative-final-tests.xml --durations=10 -q
```

**431 passed, zero failures/errors/skips, 112.83 seconds.** Includes 56 cooperative
tests, 20 baseline runs and exact replays, browser inspection, CLI integration,
file-backend replay, and engine/extension/presentation regressions. The separate
remote PostgreSQL/MinIO space-storage suite was not run; no storage code changed.
Affected Ruff and strict mypy (9 production files) pass. Documentation diff checks
pass. Existing market/frontend uncommitted changes were preserved.

Saved demo: `data/cooperative-demo-20261205/cooperative.html` with JSON, full
recording and screenshot. Independent CLI replay verified final hash
`fe93bdab581192178fd2868265826fc4d820f9afe35ed0d017aab8e718f598ae`.

Baseline findings: all five arms solve the three feasible fixtures and fail the
infeasible fixture. All arms require one repair on `revision` and finish at task
time 8. On `priorities`, the critic avoids one failed evaluation compared with the
unreviewed team (8 vs 11 accepted actions), but the best single-worker controls
already solve it in 4 actions. On `revision`, criticism adds overhead (15 vs 11
team actions) without improving the final schedule. These fixtures validate the
workflow; they do not establish a general multi-agent performance advantage.

Milestone 1 complete. Model/tool runtimes and LangGraph remain deferred.

Follow-up: [analysis UI, timeline progress and performance audit](cooperative-analysis-audit.md).
The acceptance evidence above records the earlier milestone implementation; the
follow-up changes execution/schema provenance and adds separate validation evidence.
