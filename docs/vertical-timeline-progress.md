# Run interpretation and vertical timeline

Scope: a chronological run narrative, grouped recorded interactions, readable
information/intervention events, agent observations and state comparisons, model
evidence, and optional technical identifiers. Domain semantics stay in pack hooks.

## Phase 1 — recorded interpretation contract

Add pack-owned categories, participants, scope and grouping hints; recorded
interaction detail and initial/final state projections. Preserve unknown events,
exact boundaries, inherited provenance and original evidence.

Sweep 1: checked grouping against exact commit boundaries, scheduled proposals
versus executed outcomes, and money/settlement semantics. Groups are restricted
to the same commit; trade totals do not claim settled balances. Previous-decision
navigation is labelled temporal, not causal.

Sweep 2: checked pinned views, inherited-source ownership, missing packs, model
artifact access, and unknown events. Fixed unavailable-pack state-summary failure;
raw interaction evidence stays readable. Added a stale-view regression.

Verification: first gate 14 tests passed; typing passed. Import-order lint fixes
and the missing-pack/stale-view regression are included in the final phase gate.
Post-sweep gate: 15 passed.

## Phase 2 — vertical navigation and drill-down

Scrollable chronological cards, grouped interactions, append-only pagination,
filters and jump-to-time; a persistent detail panel with recorded actions,
observations, model calls and full technical evidence.

Sweep 1: inspected tab/load races, asynchronous selection, grouping boundaries,
and return navigation. Fixed stale tab completion moving the shared timeline and
preserved the original scroll anchor when following detail links.

Sweep 2: exercised bounded pages, filter semantics, raw evidence, model statuses,
and responsive layout. Corrected a test that assumed the AI trade was on page 1;
the timeline intentionally loads bounded pages. Added readable settlement/fee
fields and publication availability times rather than leaking raw units.

Post-sweep browser gate: 2 passed on the file backend, including grouped AI trade,
recorded model response, paging, time range rejection, focus return and mobile layout.

## Phase 3 — overview, agent inspection and integration

Initial/final state changes and per-agent observations, information scope,
context-preserving navigation, responsive layouts, pack-author documentation.

Sweep 1: reviewed snapshot-versus-observation semantics, agent confidentiality,
delayed information, model evidence and state comparisons. Agent knowledge uses
only its recorded views; overview comparisons use initial/latest snapshots and
do not claim reconstructed intermediate state. Corrected previous-view selection
when a separately recorded view is newer than a decision view.

Sweep 2: checked concurrent agent-panel requests, empty/missing state facts,
information-space membership, publication/receipt timing and identifier exposure.
Added a request generation guard for agent switches, retained unavailable facts
in state tables, and bounded original-publication lookup. Store IDs moved under
connection details. Unknown events and unsuccessful model decisions remain visible.

Post-sweep gate: 20 passed, 2 PostgreSQL variants deselected. Includes browser,
API projections, private observations, publication links and non-market facts.

## Final integration gate

Run real stored market and non-market examples through the API and browser;
verify replay is not invoked during inspection, no provider is called, exact
event boundaries and model evidence survive navigation, and inaccessible/stale
records are not presented as current. PostgreSQL tests require a configured
remote test store; explicitly report if only the file backend was exercised.

Completed on the file backend with local HTTP servers and Chromium:

- Broad browser/API/inspection/story/architecture gate: 53 passed; two legacy
  browser assertions failed because they assumed the former layout. Updated the
  empty-feed visibility assertion and narrowed the nested-details selector.
- Final affected-flow gate: 23 passed, 4 PostgreSQL variants deselected. Includes
  both corrected browser tests, vertical timeline tests, pack projections,
  stale/missing-pack evidence, configured information spaces and state comparisons.
- Additional model-outcome gate: 2 passed. Explicit hold remains a successful
  decision; malformed output remains a schema error rather than inferred hold.
- Ruff passed; mypy passed across 107 source files; `git diff --check` passed.
- Reviewed the mobile browser screenshot; tightened state-table columns so
  initial and latest values both remain visible. No horizontal page overflow.

Final review also preserved pack-defined intervention categories/authors when
adding recipients, restored unknown events to the Other filter, and removed
silent model-text truncation. Browser tests use recorded fake-adapter decisions;
no paid provider calls or simulation replay occur during UI inspection.

PostgreSQL/MinIO variants were not run in this gate. Z440 was not redeployed.
Filtering and the activity overview describe loaded pages; publication lookup
is bounded and reports when the matching source is not found. Agent observations
and world snapshots remain explicitly distinct.

## Additional pre-commit sweeps

Sweep 1 reviewed evidence ordering, optional pack failures, exact commit/model
binding, and snapshot fallback. Fixed a same-time ordering bug where an older
decision view could replace a newer separately recorded agent view. Pack projection
errors now preserve readable model input/output and report unavailable state
interpretation instead of blocking the rest of the run. Regression gate: 22 passed,
9 PostgreSQL variants deselected.

Sweep 2 reviewed pagination, unapplied filters, failed reads, stale responses,
and panel navigation. Pagination now uses the applied time range even when inputs
have been edited. Failed range requests retain the existing timeline; failed agent
reads show a retryable error instead of a permanent loading message. Interaction
detail can be closed while loading. Browser regression gate: 3 passed, 3 PostgreSQL
variants deselected. Ruff and mypy passed across the application.

Final combined end-to-end gate: 62 passed, 37 PostgreSQL/MinIO variants deselected
in 279.61 seconds. Uses real stored simulations, local HTTP servers and Chromium;
model responses are supplied by the fake adapter. JUnit results are saved locally
at `data/vertical-timeline-final.xml` (ignored generated evidence).

```powershell
.venv/Scripts/python.exe -m pytest tests/test_explorer_browser.py tests/test_activity_browser.py tests/test_explorer_http.py tests/test_inspection.py tests/test_story_api.py tests/test_timeline.py tests/test_presentation.py tests/test_architecture.py -k 'not postgres_minio' -q --junitxml=data/vertical-timeline-final.xml
```
