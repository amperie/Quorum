# Read-only explorer implementation

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Scope: the agreed read-only explorer, recorded-evidence inspection and descriptive comparison. Follow `ui.md`; execution/forks, saved analyses, statistical estimators and lifecycle mutations remain deferred. PostgreSQL/MinIO is the development and acceptance backend; file parity remains required.

1. Shared bounded discovery/evidence queries and consistent read views; live database and file contract tests.
2. Backend-neutral explorer services and authenticated HTTP API with generated OpenAPI; access, precision, missingness and error tests.
3. Browser run explorer, experiment discovery, filters, metrics, artifacts and lineage; browser workflow tests.
4. Synchronized timeline/state/model evidence and descriptive comparison/first divergence; full integration and browser E2E on both stores.

Each phase gets two bug sweeps, fixes, relevant tests and a commit. Finish with two system sweeps, complete regression/E2E, documentation and push. No simulation source edits during replay acceptance.

Initial implementation choices: FastAPI with a small bundled browser client; server-side researcher credentials from `.env`, loopback hosting by default, no browser-selected access roles. Typed bounded evidence queries consolidate related S05–S10 operations rather than proliferating nearly identical methods. The first read view uses strict store revision consistency: any intervening mutation requires refresh, never silently mixing panel versions. This is conservative and does not promise append-tolerant MVCC snapshots or high-throughput querying.

## Phase 1

Implemented shared discovery, name search, joined run summaries, revision-bound pagination, read views, bounded evidence/lineage, definition lookup and bounded logical artifact reads. No schema migration is needed. Sweep 1 checked empty-result validation, stale cursors, scope/access and resource limits. Sweep 2 added rejection of forged event boundaries and unsupported timestamp filtering, and checked ancestor capture and fork cutoffs. Gates: 29 initial checks, then 28 final checks across live PostgreSQL/MinIO and files; each service run also passed 13 PostgreSQL migration tests. Lint and typing pass. Queries remain correctness-first bounded scans inside backend transactions.

## Phase 2

Added `ExplorerService`, authenticated FastAPI routes, typed query DTOs/OpenAPI, counter-safe wire serialization, bounded attachment downloads, safe errors and a YAML/.env composition root (`quorum serve`). Sweep 1 checked authentication, unknown fields, ownership, decimal-string counters and stale views. Sweep 2 fixed actual-body limits even with a false Content-Length, uniform HTTP errors and discovery revision races; added response-budget and write-route rejection checks. Final combined gate: 24 tests on PostgreSQL/MinIO and files plus 13 live migration tests. The supported HTTP test client replaces its deprecated predecessor; five local adapter checks passed after that dependency change. Lint and typing pass.

## Phase 3

Implemented a bundled responsive browser explorer with in-memory authentication, experiment navigation, global server-side filters, paginated run/evidence lists, metric definitions, safe downloads and lineage. Sweep 1 exercised actual-engine recordings through both HTTP servers, login, filtering, download, stale-view recovery and narrow screens (13 browser/HTTP checks passed). Sweep 2 tested rapid selection changes and hostile recorded names, fixed stale detail/pagination races and corrected long-name button wrapping and microsecond labels. All four expanded browser workflows passed on PostgreSQL/MinIO and files; each live harness also passed 13 migration tests. Desktop/mobile screenshots were visually inspected and retained under `data/ui-evidence`.

## Completed delivery stages

- 4A: pinned inherited timelines, recorded state/view inspection, metric series and descriptive comparison services/HTTP. Gate: file and live PostgreSQL/MinIO fixtures for cutoffs, missingness, incompatible runs, exact values, bounds and stale views; two bug sweeps.
- 4B: synchronized browser timeline, state/model inspector, charts and explicit baseline comparison. Gate: real-engine browser workflows on both stores, narrow-screen/keyboard checks and two bug sweeps.
- 5: YAML-configured CLI server/process lifecycle with `.env` secrets. Gate: startup, status, shutdown, invalid configuration and secret-handling checks; two bug sweeps.
- Final: system correctness and adversarial sweeps, regression/integration/browser checks, documentation and publication. Saved statistical analyses, mutation controls and executable forks remain outside this read-only delivery.

### 4A evidence

Implemented inherited segment pagination, pinned time/phase/commit inspection, recorded agent/monitor perspectives, explicit snapshot availability, descriptive event/config/metric comparison and first recorded observation/action/snapshot differences. Added trusted run-scoped descriptors, exact/downsampled series and registered market price/volume sample decoding. Sweep 1 checked inherited cutoffs, future-state exclusion, missing/failed data and actual observation timestamps; fixed old initial-snapshot labeling. Sweep 2 checked malformed cursors/JSON, finite series, exact-point budgets, distinct selections, incompatible metrics and unmatched suffixes. Added exact commit selection to avoid mixing same-time transitions. No engine execution or provider calls are used by inspection.

Gates: combined backend/API tests passed 35 cases; final expanded inspection tests passed 16 cases on file and live PostgreSQL/MinIO; each disposable-service harness passed 13 migration tests. A redundant sandbox-only run stalled and was stopped; the completed external harness supplies the gate evidence. Scoped Ruff and mypy passed. Tests record explicit unsupported intermediate state instead of inventing reconstruction. Concurrent Bedrock work is outside this change.

### 4B evidence

Connected the shared time/phase/commit selection to paginated timelines, recorded snapshots and agent/monitor views, model prompt/response downloads, trusted series charts and exact keyboard-accessible points. Added explicit baseline swapping, configuration/provenance, observed divergence groups, checkpoint availability and exact server-side arm/split/campaign/template/config filters. Sweep 1 checked real engine recordings, perspective/time synchronization, downloads and exact chart values. Sweep 2 checked rapid selection races (fixed stale event responses), baseline selection order, empty/unsupported data, narrow layouts and chart keyboard interaction. Comparisons now show an explicit loading notice.

The combined live PostgreSQL/MinIO and file gate produced 23 passes and one file-browser loading timeout (5-second test default); the affected workflow passed on rerun with actual loaded snapshots required. All 24 distinct cases therefore passed, including eight browser workflows and 16 inspection cases. The harness also passed 13 migration checks. Browser waits now allow 20 seconds for real file locks/remote artifact I/O; this is not a scalability claim. Desktop/mobile screenshots under `data/ui-evidence/phase4-*` were inspected, including the fully loaded file-backed comparison. Production web lint/type checks passed. Final system verification follows the CLI stage.

### 5 evidence

Added `quorum ui init-token/start/status/stop/serve` and retained `quorum serve`. Settings and log paths resolve from deployment YAML; secrets resolve from its `.env` file. Background servers launch without a visible Windows console. Authenticated operational endpoints verify configuration/instance identity before graceful shutdown; there is no stored-PID kill. See [usage](ui-usage.md).

Sweep 1 checked startup/readiness, duplicate starts, token preservation and relative paths; fixed a route collision and Windows connection-refusal timeout. Sweep 2 checked unauthorized/stale shutdown, a different configuration on the same port, invalid hosts/token names, configuration/log collisions, wrong-store startup cleanup and secret-free output/logs. Five tests passed, including real subprocess startup/status/shutdown and failed-start cleanup. Production CLI/web lint and typing passed. Storage service and simulation-worker management are excluded per the user's clarification.

## Final system verification — November 27, 2026

System sweep 1 reviewed cross-panel consistency, event identity, model-version compatibility, exact numeric values and graceful server lifecycle. Comparison normalization now ignores only registered engine trace identities; arbitrary payload fields remain significant. Actual recorded model identity/coverage differences suppress numeric deltas. System sweep 2 reproduced object-valued `type` fields, duplicate JSON keys, non-finite JSON numbers and integers beyond the browser plotting range. Fixed all four and retained regressions. Large integers remain exact in API results; unsupported plotting range is explicit. Browser assertions require both comparison snapshots and both timelines before capture.

Completed gates:

- `pytest tests/core tests/toy tests/market tests/e1/test_e1_models.py tests/e1/test_scripted.py -q`: **421 passed**, 130.22s.
- Live disposable service harness over explorer storage/HTTP/inspection/browser, UI process lifecycle and engine recording/replay: **66 passed**, 411.65s, plus **13 migration tests**.
- After the final JSON/comparison fixes, the live harness over inspection, engine replay and all browser workflows: **33 passed**, 341.93s, plus **13 migration tests**. Both file and PostgreSQL/MinIO are exercised; the focused cases overlap the broader gate and are not additional independent coverage counts.
- `ruff check src tests/core tests/toy tests/market tests/e1 tests/test_inspection.py tests/test_ui_process.py`: passed. Existing unrelated root-test/database lint findings remain outside this scoped gate.
- `mypy src`: **86 source files passed** under existing repository typing configuration.
- Patch whitespace and documentation links checked. Desktop/mobile comparison and exact chart screenshots visually inspected under `data/ui-evidence/phase4-*`.

An extra broad invocation included the concurrently developed Bedrock pilot's long full-window test; it was stopped without a completion claim. The established regression gate above was then run to completion. No acceptance of the separate live-pilot work, no live provider call, and no new full 15-run E1 research result is claimed by this UI task. Concurrent changes were preserved; only UI-related documentation hunks were staged in shared files.

Delivered scope is the read-only explorer with recorded evidence and descriptive comparison, plus UI-only CLI lifecycle. Saved statistical analyses, data lifecycle mutations, checkpoint resume and executable forks remain deferred. Historical state availability and conservative read/byte/work budgets are documented in [UI usage](ui-usage.md).

### Single and bulk run deletion — November 28, 2026

Delivered row-level Delete, checkbox selection, Select all loaded runs, and Delete
selected with a backend-generated confirmation. The service reuses one storage
plan for the entire selection, rejects stale previews and active/pending-recording
runs, preserves surviving dependencies/shared bytes, and uses the plan fingerprint
for retry identity. Pending artifact cleanup is reported with a retry action.
Experiments and unselected descendants/analyses are not implicitly deleted.

Validation: the HTTP/storage/browser regression gate passed 63 tests plus 13 real
PostgreSQL migration checks. The final expanded deletion gate passed 18 tests on
file and PostgreSQL/MinIO backends, plus 13 migration checks. Coverage includes
single/bulk confirmation and cancellation, backend removal, shared artifact
preservation, parent/child selections, authentication, stale previews, analysis
and active-run blockers, and cleanup outage/retry. Ruff and mypy (106 source files)
passed. The mobile confirmation screenshot was visually inspected at
`data/ui-evidence/run-deletion-mobile.png`. All stores and service containers used
for deletion testing were disposable; no existing project runs were deleted.

Final focused command:

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/test_run_deletion.py tests/test_storage_contract.py tests/test_explorer_browser.py -k 'deletion or lineage_and_subtree_cleanup' -q
```
