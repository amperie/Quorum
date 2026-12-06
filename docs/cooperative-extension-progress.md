# Cooperative extension implementation

## Stage 1 — boundaries and contracts

Defined the layer, task-provider, recording, visibility, presentation and version
contracts in `specs/contracts/cooperative-extensions.md`. Existing scheduling is
explicitly retained as legacy compatibility; new task implementations must not
import it. The first workflow remains bounded coordinator/worker/critic operation.

Correctness review: separated task acceptance from critic rating and engine status;
kept typed immutable content and recorded evaluation as authoritative evidence.
Integration review: checked ScenarioPlugin, ScenarioProtocol, codec registration,
source provenance, information-space and presentation contracts against current
code. No engine/discovery redesign is required. Documentation-only gate: diff check.

## Stage 2 — generic workflow

Added immutable task-independent records, authenticated transitions, revision and
multi-parent synthesis, engine adapter, information spaces and injected pure task
hooks. Correctness sweep checked success gating, phase rules, duplicate submission
and lineage identity. Adversarial sweep checked spoofing, unknown/foreign parents,
reserved roles and action exhaustion. Gate: six workflow/codec tests passed.

## Stage 3 — scheduling extension

Moved the new runtime's scheduling domain into quorum.tasks.scheduling; retained
the old entry point untouched as legacy compatibility. Correctness sweep compared
candidate schedules, rounds, outcome and evaluations on four fixtures with/without
critic. Integration sweep checked direct-write refusal, delivered-space visibility
and missing-agent timeout. Gate: 15 workflow/scheduling tests, strict typing, plus
installed run/replay passed.

## Stage 4 — experiments

Scheduling owns its five arms and twenty fixture/condition comparisons. The first
integration check caught unresolved workers in arm overrides; fixed by resolving
configuration before applying overrides. Correctness sweep verified matched budgets
and outcomes; compatibility sweep replayed all twenty outputs. Both experiment
tests passed (26.32 seconds).

## Stage 5 — shared analysis

Added task-independent summaries, recorded submission lineage, workflow facts and
common counts, composed with task-specific samples and descriptions. Correctness
sweep checked domain explanations retain shared classification and parent links.
Boundary sweep enforces no task/service/UI imports in runtime and no legacy imports
in new tasks. Three analysis/installed-replay checks passed; strict typing passed.

## Stage 6 — presentation extension

Added declared artifact panels, bounded recorded-data API and build-time viewer
registry. Shared lineage, schedules, code diff and standard fields use the same
service. Correctness sweep checked paging, undeclared evidence and read-view bounds,
plus backend replay. Usability sweep covered lazy requests, pagination, keyboard
expansion, safe source text, mobile width and unsupported-viewer fallback. Both
backend/browser gates passed after fixing React's test-bundle environment.

## Stage 7 — second-domain proof

Added a deterministic coding fixture without changing the cooperative workflow.
Two individually incomplete repairs synthesize into a passing two-parent result.
Correctness sweep checked partial-vs-merged acceptance and recorded six-case results.
Adversarial sweep checked base revision, path spoofing, merge conflicts and unsupported
Python syntax without executing submitted code. Nine coding/boundary/replay tests
passed. Live coding/research tools remain a separate execution integration.

## Stage 8 — final validation

The combined legacy/new cooperation and core-extension gate passed 140 tests.
After the usability changes, the final extension gate passed all 32 tests, including
both real production-UI workflows, twenty experiment run/replay pairs, file-store
replay and source/version bounds. Frontend unit gate: 23 passed. TypeScript, ESLint,
Ruff, strict typing of changed typed modules, lockfile validation and build passed.
An initial sandbox-local uv cache write failed; rerunning with a workspace cache
completed the offline lock check. No dependency changes were required.

### Bug sweeps

Correctness review verified state transitions, lineage, evaluator scope, immutable
codec round trips, reserved roles, observation permissions, missing-agent/budget
termination and preservation of domain summary metrics. Task final_metrics may
extend but cannot change shared outcomes; a negative contract test enforces this.
Integration review found and fixed unresolved experiment defaults, HTTP query DTO
composition and missing saved tab IDs. Old recording namespaces and legacy code
remain intact; historical replay still requires compatible recorded provenance.

### Usability sweep 1 — meaning and clarity

Replaced raw scheduling error codes with descriptions of the failed constraint.
Explained scheduling strategies, labeled completion time with units, surfaced
Passed/Failed/Not evaluated while results are collapsed, added job requirements,
and used a common scale for comparing schedule bars. Coding check rows distinguish
expected from recorded results; revision hashes live in expandable identifiers.
Plain-language changes do not recompute or invent evaluation evidence. Readability
tests check the distinctions, and desktop/mobile screenshots were inspected.

### Usability sweep 2 — navigation and evidence

Added exact source-version navigation across pages with keyboard focus on the
opened result. Checked download contents, pagination, missing/ambiguous source
IDs, stale read-view bounds, local retry, unsupported viewer/version fallback,
keyboard expansion and mobile overflow. Four focused usability browser checks
passed; final production UI checks also open task requirements/test results,
timelines, round headings, information graphs and message details without errors.

### Performance sweep

Consolidated panel reads into one backend read snapshot. On the same recorded
runs, warm median panel latency fell from about 96–102 ms to about 29 ms. Final
sequential fresh-run profile: legacy 3.21 s, scheduling 2.99 s, coding 2.27 s total;
these are local fixture timings, not a general speedup claim. Warm overview queries
were about 32–33 ms, timelines about 18 ms, and panels about 30–31 ms. Panel paging
bounds returned rows; source artifact parsing remains subject to artifact size and
byte budgets. Large-content formatting is deferred to expansion.

Evidence under `data/cooperation-refactor/`: `backend.xml`, `final.xml`,
`usability-browser.xml`, application screenshots, and `profile-release/profile.json`.
The runtime is deliberately still the bounded coordinator/workers/critic workflow;
live agents/tools and arbitrary dependent-subtask execution are future extensions.
