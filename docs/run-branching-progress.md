# Run branching implementation

Branch: `feature/run-branching`. User authorized this exception to the main-only workspace rule.

## Gates

1. Checkpoint semantics and verified restoration; two bug sweeps.
2. Independent child execution, ancestry, replay and budgets; two bug sweeps.
3. Validated information and decision interventions; two bug sweeps.
4. Branch creation and multi-run comparison UI; two bug sweeps.
5. Evidence-backed divergence investigation; two bug sweeps.
6. Matched repetitions, nested/historical branching; two bug sweeps.
7. Full regression and end-to-end checks.

## Decisions

- Fork immediately before a decision round; checkpoint identifies the preceding committed boundary.
- Initially reconstruct checkpoints by verified replay with recorded model responses. This restores policy/observer state through their normal transitions without serializing arbitrary Python objects. No provider calls are permitted during restoration. Direct snapshot hydration is a future optimization.
- Keep the original scenario horizon. Model and event limits cover the whole trajectory, including inherited usage. Launch requests also bound aggregate remaining model calls/tokens.
- Every child has its own identity and continuation recording. Ancestral artifacts remain dependencies. No branch merging or arbitrary state editing.
- New random continuation seeds affect only post-fork decisions; recorded prefix replay retains its original seeds.

## Evidence

Phase 1 passed: 8 checkpoint tests, including a fresh Python process restore.
Sweep 1: reviewed boundary ordering, state equality, missing responses, and sibling isolation; added explicit pack opt-in and offline-gateway validation.
Sweep 2: adversarial commit/hash/code/boundary corruption and process restart; fixed boolean schema acceptance and identified policy-owned namespaces, now covered by an explicit pack hook.

Phase 2 passed: child replay, duplicate launch keys, inherited budget exhaustion,
parent retention, and export/import restoration. Existing recording/replay tests
also passed (16 tests in the first sweep). Sweep 1 found and fixed immutable
lineage provenance verification; sweep 2 covered dependency deletion, bundle
portability, and budget accounting.

Phase 3 passed: 10 branch integration tests. Sweep 1 caught same-time injection
ordering: boundaries now precede the round's same-time events, allowing normal
CONTROL publication, DELIVERY, MODERATION and DECISION ordering. Sweep 2 verified
private audience isolation, policy-call skipping, recorded overrides, out-of-range
rounds, unknown actors, reserved actions and malformed payloads. Information is
delivered through ordinary spaces; publication does not imply agent use.

Phase 4 passed. Sweep 1 fixed the server lifespan API, static asset allowlist,
and accessible select labels found by real HTTP/browser execution. Sweep 2:
browser-created three children, comparison and all-child replay passed; three
chart series, distinct colors, visibility toggles and fork marker passed.
Independent cancellation and aggregate budget tests passed, including exact
replay of a cancelled continuation. Existing HTTP tests passed. Jobs are local
to the web process; durable runs remain discoverable after a server restart.

Phase 5 sweeps: unchanged siblings show no action/observation/state difference;
an override produces its first action difference at the intervention round and
its observation difference later. Sweep 1 removed space trace IDs from semantic
information comparison. Sweep 2 distinguished intentional skipped policy calls
from changed model versions, preserving valid metric differences. Shared history
is collapsed, intervention provenance is shown, and divergence controls jump to
synchronized recorded evidence. Measurement divergence uses compatible recorded
round series; state divergence remains explicitly limited to stored snapshots.

Phase 6 passed its focused gates. Sweep 1 tested nested checkpoints, ancestral
segment references, exact grandchild replay, matched seed repetitions, duplicate
pair rejection and missing-pair exclusions. Sweep 2 tested Market and E1 pack
continuations, cancellation, chart visibility and comparison limits. The E1 smoke
case uses its supported 17-round golden fixture, not an invalid shortened horizon.
Review found E1 prompt filtering omitted generic injected text; delivered injected
text is now included as additional information. Names with different intervention
definitions and incompatible configurations/metrics cannot be pooled. Counts and
variability explicitly distinguish continuations from checkpoints.

Final validation underway: ruff clean; mypy clean across 123 source files. Small
pre-existing market setup/decode type issues were repaired without changing
successful-run behavior. Disposable PostgreSQL/MinIO migration harness passed 13
checks. Full regression and browser E2E results will be recorded below.

Final-review corrections:
- Preserved logical simulation IDs for unchanged continuations; storage namespaces
  physical event/model IDs by child run. The Market regression now confirms equal
  parent/sibling final hashes with disjoint stored event IDs. Override client IDs
  are unique across nested rounds.
- Strictly decode nested action payloads and reject unknown fields at every level.
- Bound launch-key syntax and reject duplicate named seed cells and inconsistent arms.
- Rebind round-metric hooks to the child's resolved configuration after restoring
  the prefix. Its regression confirms the child ID and seed reach the hook.
- Browser controls handle boolean/nested payloads, reject empty seed entries and
  enforce the expanded child count. A delivered-information prompt regression passes.

Additional browser validation passed on the file backend: actual Market series
overlay (three lines), fork marker, visibility and mobile layout. Multi-run URL
restoration and comparison-only recorded lineage reads have been wired; their
final regression passed in the follow-up browser run (6 passed, 2 remote cases
deferred to the service-backed full suite).

The first full regression was invalidated by concurrent non-branching source edits
during E1 replay (code fingerprint mismatch). It was stopped, preserving those
edits. One missing exception binding in the concurrent storage change was repaired
after lint detected it. The final regression runs the full service-backed collection
and the long E1 acceptance matrix separately. Results are pending below.

Final E1 acceptance: `tests/e2e/test_e1_e2e.py` — **3 passed in 1905.35s**.
This includes the complete scripted/fake matrices with fresh-process offline
replay and the invalid-model-output/partial-window case. JUnit evidence:
`data/run-branching-e1.xml`. The disposable database migration checks again
passed all 13 tests. The main regression finished with 1,208 passed, 7 failed,
44 setup errors and 2 skipped. Failures exposed an architecture boundary violation,
outdated browser selectors, a mock-sensitive Ray log statement and a stale-view
browser race. Setup errors traced to a CLI test leaking AWS_PROFILE into later
tests. The architecture, selector, logging and environment cleanup fixes are in
place; the architecture/Ray/CLI follow-up passed 32 tests. Final results below
supersede this intermediate run.

## Added phase: lossless recording/storage deduplication

User explicitly requested shared references, compression before writing large
MinIO artifacts, and removal of as much redundant data as possible. This is part
of the active task, in addition to finishing branching and its regression.

Measured the existing ten-agent, 100-round scale test: 1,974 commits, 468.250 MB raw
recording, 687.665 MB file catalog snapshot. Query event bodies occupy 228.066 MB;
100 `core.decided` events account for 218.234 MB of that. Replay commits repeat
226.188 MB of event bodies. Standard zlib compression alone reduces the raw stream
to 22.236 MB. Full measurements: `data/run-branching-storage-audit.json`.
The engine records accumulated delivered space items in each decision view;
market snapshot `history_limit: 1` does not bound that accumulated delivery history.

Implemented storage design:
- A content-addressed, integrity-checked pool for encoded immutable records, shared
  by stored commit/event bodies. Resolve references at storage read boundaries so
  existing public API values, logical commit hashes and replay behavior stay exact.
- Compact reference frames for raw recording, with definitions recorded before
  use and legacy stream support. Preserve raw crash recovery/audit capability.
- Compress large artifact blobs before upload, preserving original logical byte
  lengths/checksums and transparent reads. Include local storage where practical.
- Keep payload dependencies through bundle transfer and reclaim unused nodes on
  deletion. Do not truncate agent-visible history or change simulation semantics.
- Two sweeps for this phase: corruption/recovery/compatibility, then cross-backend
  lifecycle, branch replay, bundle/deletion and browser behavior. Measure size
  reductions on the same scale fixture and run end-to-end verification afterward.

Prototype result (`data/record_references_draft.py`, not production code yet): all
1,991 raw frames round-trip exactly. 16,258 shared nodes occupy 19.549 MB; reference
frames occupy 32.946 MB versus 468.250 MB originally, or 3.911 MB with compression.
The prototype report is `data/run-branching-reference-audit.json`.

Phase 7 sweep 1: reference packing, transparent reads, legacy raw recovery,
compression bounds, corruption handling, bundle restore, deletion and exact
branch replay were exercised. The file reference/branch suite passed 20 tests;
architecture/file performance/models passed 25. Service-backed storage/branch
checks passed 53 tests, with one reproduced pre-existing browser refresh race.
Review fixed migration catalog registration and malformed escape/reference
handling. MinIO tests inspect actual object lengths and encoding metadata.

Phase 7 sweep 2: fixed mutable aliasing between reconstructed reference values
and bounded expanded JSON size before allocating detached values. Browser refresh
now serializes refresh work and invalidates in-flight cached reads; request cleanup
cannot discard a newer request with the same key. The focused service-backed
browser/branch/chart suite passed **18 tests in 176.95s**, including both backends,
the reproduced refresh race, launch/reload/replay and actual multi-series charts.
The final whole-project acceptance is running.
Final lint, mypy (125 source files), and whitespace checks pass.

Final E1 acceptance after storage integration: **3 passed in 1902.98s**;
`data/run-branching-e1-final.xml`. The full regression exposed one stale deployment
assertion that assumed exactly two production migrations. Installation, runtime
permissions, repeated upgrade and replay had passed; the assertion now derives
the expected count from the catalog. The complete deployment rerun passed **9
tests in 16.44s** (`data/run-branching-deploy-final.xml`). No Python production
source changed during acceptance. Additional legacy-stream and corrupted-gzip
coverage passed 11 file/unit tests.

Final ten-agent, 100-round CLI/storage/API scale fixture passed. Same workload:
1,974 commits, 16,258 shared nodes. Catalog snapshot decreased from **687.665 MB
to 24.933 MB** (96.4%). Retained raw recording decreased from **468.250 MB to
4.043 MB** physically (99.1%); its uncompressed reference stream is 33.355 MB.
The complete new store occupies **30.112 MB**. The 7.078 MB final-state artifact
occupies 0.937 MB with reference packing and gzip. Measurement evidence:
`data/run-branching-final-storage-sizes.json`. All original API assertions passed;
history and scientific values were not truncated. Measurements compare the same
fixture before/after, not an in-place rewrite of the earlier recording.

Fresh-process offline replay of that complete compact scale store also passed,
with `replay_verified: true` and the recorded final hash preserved. Evidence:
`data/run-branching-scale-replay.json` (748.57s total, 59.94s storage reads).

The three-asset, ten-agent, 100-round CLI -> storage -> HTTP/browser -> exact
replay acceptance also passed. Desktop/mobile evidence was visually checked:
`data/ui-evidence/scale-run-desktop.png`, `scale-run-mobile.png`, and
`scale-acceptance.json`. The original ambiguous run-button selector is fixed.

Final full service-backed regression completed in **5406.85s**: **1,269 passed,
1 failed, 2 skipped, 20 subtests passed**. The sole failure was the stale migration
count assertion described above; the corrected complete deployment suite passed
9/9. The two skips are explicitly opt-in workflow performance audits, not omitted
backend or replay tests. No unresolved test failures remain after that targeted
rerun. The separate E1 suite passed 3/3, both large-scale exact replays passed,
and the second cross-backend storage/branch/browser sweep passed 18/18.

Reports: `data/run-branching-final.xml`, `data/run-branching-deploy-final.xml`,
`data/run-branching-e1-final.xml`, `data/run-branching-storage-sweep2.xml`, and
`data/run-branching-validation-summary.json`. Disposable PostgreSQL/MinIO services
were stopped by the harness. Work remains uncommitted on `feature/run-branching`;
concurrent changes were preserved. All seven phases and both sweeps per phase are
complete. Existing historical artifacts were not rewritten; deployment requires
the new migration and updated readers/writers.

## PR integration with main

Committed the completed feature work and integrated main through `9650afd`,
preserving its Ray/CLI logging, experiment charts, and efficiency configuration
fixes. Resolved overlapping CLI, logging, compressed MinIO upload, UI asset,
and test changes. Added type annotations at the new logging/chart boundaries.

Post-integration checks: 112 targeted CLI/Ray/branch/storage/browser tests passed;
one remote-only case was exercised in the separate service-backed run. That run
passed 19 storage/recording tests and 13 migration checks. Architecture and bundle
checks passed 14 tests, with one remote-only bundle case skipped in that local
batch. Ruff, mypy (127 source files), and whitespace checks passed. Earlier full
acceptance and large-scale replay evidence above predates this main integration.
