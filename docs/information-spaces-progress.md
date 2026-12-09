# Information spaces implementation gates

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Scope: opt-in named spaces, static reader/writer membership, immutable source and
projection records, versioned identity/delay/top-level-redaction routes, and exact
record/replay using the existing engine and delivery infrastructure. Existing
scenario views, publications, observers and packs remain supported. No live calls.

Subsequent review: [two additional bug sweeps and complete end-to-end tests](information-spaces-review.md),
including the example's nonzero-start correction and real storage-service/bundle replay.

## Phase 1 — contracts and pure routing

- Implement validated topology, access policies, provenance and pure transforms.
- Test invalid membership/routes/cycles, immutability, redaction and deterministic IDs.
- Gate: correctness sweep, adversarial sweep, focused tests, lint and strict typing.
- Status: accepted. Correctness sweep reviewed access, topology validation,
  ordering, IDs and transforms; added missing time/lineage validation. Adversarial
  sweep covered diamond graphs, redaction preservation, invalid fields and a
  1,100-space DAG without recursive traversal. 43 focused contracts/delivery/space
  tests passed; affected Ruff and strict mypy passed. No engine behavior changed.

## Phase 2 — transactional engine integration

- Add opt-in configuration and engine state, authenticated writes, queued routing,
  delivery/hold semantics, scoped observer delivery and replay registration.
- Test visibility timing, permissions, rollback, holds, provenance and exact replay;
  run existing core/toy regressions before proceeding.
- Gate: two sweeps, regression tests, lint and strict typing.
- Status: accepted. Correctness sweep reviewed authenticated/system writes,
  phase ordering, source IDs, candidate snapshots and sink publication; added
  an availability guard to the pure publisher. Integration/adversarial sweep
  covered member-only observer inputs, privileged audit access, held/duplicate
  deliveries, late holds, horizons, empty worlds, reserved IDs, legacy views and
  messages, and rollback at source and route commits. Core/toy regression gate:
  267 passed; three additional denied-write/filter regressions were added and the
  expanded 24-case space-engine suite passed. Affected Ruff/strict mypy passed.
  Exact reset replay matches all commits; changed route version fails closed.
  Initial sandbox test attempts failed to allocate temporary directories; the
  successful runs used approved execution with working temporary-file access.

## Phase 3 — example, documentation and integration acceptance

- Supply a runnable, offline example and a detailed pack-authoring guide; reconcile
  the design's implemented subset and compatibility limits.
- Test the example and configuration through real run/replay, then run the full
  relevant regression/E2E suites, lint/type and documentation checks.
- Gate: correctness and integration/adversarial sweeps; record actual results here.
- Status: accepted. The standalone offline two-feed example passes real
  subprocess record/replay and overwrite-refusal tests; example strict mypy and
  Ruff pass. Guide covers API/configuration, timing, access, provenance, migration,
  intervention boundaries and unimplemented target-design features.

Phase 3 correctness sweep reconciled every documented setting and timing rule
against the implementation and example, including system-authored domain events,
reader-only observer access, typed redaction, source provenance and preservation
of legacy paths. Integration/adversarial sweep checked real subprocess replay,
overwrite refusal, hidden-field absence in slow-reader views, distinct delayed
copies, schema generation and local links. No additional source defect was found.

All 53 new cases (25 pure-space, 24 space-engine, 2 example, 2 storage-backend)
pass. The storage cases persist a populated space snapshot and projection commits
through raw recording/deferred ingestion on file and PostgreSQL/MinIO, then verify
exact engine replay from the stored commits and researcher-only event access.
Affected lint and strict example typing pass. Full production `mypy src` passes
across 95 files. Repository-wide Ruff reports 30 existing findings in 17 older
test/harness/database files; each file's finding count matches its `HEAD` version
when linted with the current configuration. These files were not modified by this
work. Whitespace, generated RunConfig schema and guide links pass.

## Combined final validation — accepted

Coordinated with the concurrent storage implementation on the same `main` checkout;
no runtime source changes occurred during validation. Source fingerprint:
`189b0357063968bc9e7a1ecda1524f2ab75d13b49e0246713f80cc08242fb72d`.

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml --basetemp=data/test-storage-final --junitxml=data/storage-final-tests.xml --durations=12 -q
```

Result: **768 passed, 20 subtests passed, one browser-test failure**, in 3055.84
seconds; all 13 migration integration tests passed. All collected space tests,
15 complete paired scripted/fake E1 runs and exact replays, and full-window model
routing/retry tests passed. No skips. The browser failure was an existing test
race: it changed the catalog before the initial inspection requests completed,
causing the panel to disappear before the intended stale-download check. The
storage task made a test-only synchronization fix, leaving runtime source intact.

The two new storage-space cases were added after full-suite collection, so a
separate disposable harness ran them together with the complete browser suite:

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/test_explorer_browser.py tests/core/test_space_storage.py --basetemp=data/test-storage-browser-final --junitxml=data/storage-browser-final-tests.xml -q
```

Result: **10 passed**, no skips/errors/failures, in 121.21 seconds; all 13 migration
tests passed again. This covers the formerly failing browser case and both new
space-storage cases. The JUnit reports and unchanged fingerprint were independently
read back in this task. Full-suite acceptance combines the original passing tests
with that focused rerun; no claim of a second complete-suite execution is made.
Both harnesses cleaned up their disposable services. A separate queued local
invocation subsequently reached the already-stopped original service: its file
case passed and remote setup timed out. The successful fresh-harness result above
is the remote acceptance evidence; no code change was needed for that timeout.

Evidence lives in ignored local `data/` paths; no credentials or raw experiments
were added to Git. Production typing, affected lint, schema/link and whitespace
checks pass. No unresolved information-space implementation defect was identified.

Deferred: dynamic membership, hierarchical spaces, retention/cursors, runtime route
edits, generative/stochastic transforms, branching and a sandbox. These are not
needed for the minimal layer and are not claimed by this implementation.

## Additional two sweeps and end-to-end acceptance

The requested follow-up sweeps are complete; see the
[review report](information-spaces-review.md) for scope, findings and commands.
Fixed the runnable example's absolute scheduling at nonzero simulation starts.
Added independent DAG, mutation-isolation and installed-pack CLI/storage workflow
tests. The final disposable-service gate passed **569 tests**, including all eight
new E2E cases, with zero failures/errors/skips, plus **13 migration checks**.
Affected lint and full production/example typing pass. No runtime source changes
were required by these additional sweeps.

## Descriptions, advertised capabilities, and model access — 2026-12-08

Implemented [scenario-authored descriptions and advertised capabilities](information-space-descriptions.md)
separately from actual route transformations. Actor observations record accessible
space directories, and the actor-bound gateway includes them in model requests.
Market models can select an allowed message destination. Both cooperative runtimes
accept metadata edits while retaining fixed permissions and routing.

UI descriptions appear in space directories/details/access rows/routes, communication
lists and event details, timeline cards, agent observations, and space snapshot
details. Event descriptions come from the recorded run configuration. Advertised
claims are labeled separately from actual transformation evidence. Production assets
were rebuilt.

### Phase 1: configuration and observations

Correctness sweep checked strict input validation, immutable schemas, codec round
trips, and independent claims/transforms. Integration/adversarial sweep checked
hidden-space isolation, write-only discovery, claims not granting permissions,
early directory availability, and replay refusal after description changes.
Gate: 69 space tests passed, then 8 focused description/replay cases passed.

### Phase 2: model context and actions

Correctness sweep checked automatic recorded prompts, schema/version provenance,
directory-inclusive negotiation context budgets, and model-selected destinations.
Integration/adversarial sweep checked hidden rooms/transformations, invalid room
configuration, sender binding, rejected destinations, and exact model-record replay.
Six new model-directory tests passed. The 63-case market/core-agent gate initially
had 60 passes and 3 old prompt-version assertions; the updated delivered-information
subset passed all 4 cases. The final 24-case directory/communication suite had
23 passes and one sandbox temporary-directory setup error; that storage/replay
case was rerun separately with permitted temporary-directory access.

### Phase 3: UI and recorded evidence

Correctness sweep checked publication, route endpoints, delivery, historical
configuration, missing descriptions, and cooperative overrides. It found that
the cooperative plugins rejected metadata edits along with topology edits; fixed
this while preserving topology rejection. Twenty-one presentation/pack cases pass.

Integration/adversarial and usability sweep checked HTML-like text, long descriptions,
claim/transform disagreement, exact author text, and desktop/mobile rendering.
Fixed a misleading “What the message says / Information routed” fallback and a
shared formatter that rounded time-like phrases inside authored descriptions.
Five final event-browser tests pass, including preservation of a 4,000-character
description containing `0.000001 seconds`. The actual production application
run/replay/browser flow and the existing cooperative application browser flow
also passed in the seven-case pass (six passed; the subsequently fixed long-text
test was the sole failure). Inspected saved desktop/mobile screenshots; no page
errors or horizontal overflow were observed.

### Broader validation and end-to-end evidence

- Engine/legacy cooperation: 428/430 initially passed. The two failures were the
  old all-observations-are-messages assertion and a browser heading expectation.
  Updated observation isolation tests passed in a 20-case focused run; the existing
  cooperative browser test passed after retaining its heading for actual summaries.
- New cooperation: 29/30 initially passed; the same old observation-type assertion
  was updated and is covered by the clean 20-case focused run.
- Frontend: 33 tests passed (including three previously present copied-build test
  files discovered by Vitest), TypeScript/ESLint and production build passed.
- Changed production modules: Ruff passed; strict mypy passed for all 11 modules.
- Offline CLI example completed and replayed with identical hash
  `926996dcb0e27f79f6ebe9f32bea4140440f86d0cbd58891f1b61762b631d953`.
- File-backed production-UI test exercised execution, storage, exact replay,
  routed/delivered event descriptions, redaction evidence, search, and mobile width.

Reports and screenshots: `data/space-descriptions/`. Initial failed reports are
retained alongside focused correction reports rather than relabeled as clean runs.
The remote PostgreSQL/MinIO integration suite was not run; storage persistence code
was not changed. No live provider calls were made; fake responses test the model
boundary without claiming spontaneous behavior. Expensive unaffected suites were
not repeated after documentation-only changes.
