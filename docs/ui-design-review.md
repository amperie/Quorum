# Evidence-first explorer redesign

## Four design iterations

1. **Available data and ownership.** Shared data includes run status, simulation
   bounds, configured actor IDs, recorded events/decisions, model-call status,
   provenance, artifacts and checkpoint lineage. These support navigation and
   evidence inspection. Scenario condition names, scientific questions, primary
   metrics, units, windows, comparisons and cautions belong to the installed
   scenario plugin. A raw field name is not a sufficient scientific definition.
   Missing presentation metadata means a generic evidence view, not guessed prose.
2. **Interpretation and evidence.** Separate completed execution from valid
   measurement, a single condition from a paired comparison, and recorded events
   from inferred intent. Every outcome needs a label, units, scope, explanation and
   source. Incomplete evidence stays visibly unavailable. Never manufacture
   intermediate snapshots or replay results. Installed presentation metadata must
   identify the versions it understands.
3. **Information hierarchy.** Experiment: question, conditions, comparative
   outcomes, limitations, then history. Run: condition and status, explained
   outcomes, then events and decisions. Technical evidence contains IDs, raw
   fields, provenance and downloads. Remove unexplained scalar dumps, duplicate
   configuration blocks, raw filenames as primary navigation and premature
   snapshot/plot controls. Show simulation time in seconds, retaining exact
   microseconds where precision is required. Use explicit tabs and progressive
   disclosure; keyboard and narrow-screen use must remain possible.
4. **Interaction cost.** Opening a view must not fetch hidden snapshots, chart
   samples, prompts or download inventories. Deduplicate in-flight loads and reuse
   completed tab results within the pinned view. Preserve stale-view rejection.
   PostgreSQL boundary checks use scalar aggregates, model bindings use joins,
   evidence reads select the relevant run. Inspect remaining repeated reads and
   pagination; do not claim latency improvements without measurement.

## Implementation gates

1. Pack-owned, versioned presentation contract and generic explanation service.
   Migrate E1 interpretation out of shared services and browser code. Test pack
   fallback, scientific validity, provenance and compatibility; two bug sweeps.
2. Coherent experiment/run/event UI driven by that contract. Remove elements
   lacking defined meaning or a clear navigation purpose. Browser tests, desktop
   and mobile screenshots, two bug sweeps and interaction-cost review.
3. Shared performance work and complete action audit. Preserve boundaries,
   filtering, paging, inherited prefixes and technical access. Two performance
   sweeps, two bug sweeps and backend/browser end-to-end tests.
4. Cross-screen narrative review; repair inconsistencies before final two bug
   sweeps and end-to-end validation. Commit and push only after these gates pass.

Earlier exploratory runs are not final validation: the initial redesign exposed
a tab-container nesting defect (fixed; four affected browser tests passed).
The earlier summary-only suite was superseded when the user expanded the scope;
its browser cases ran during markup changes and were interrupted. Final gates
must run against stable source.

## Stage 1 gate

Sweep 1 moved E1 conditions, comparisons, scientific eligibility and result prose
into the E1 plugin and introduced optional versioned presentation/series hooks.
Market and toy packs describe their own scalar outcomes. Sweep 2 checked unknown
packs, unsupported versions, duplicate metadata, metric-definition mismatch,
zero/missing outcomes and nested E1 snapshot series. Chart discovery now uses
configuration declarations rather than reading snapshots. 46 focused tests passed
(12 remote/full-E1 cases deferred to the integration gate); Ruff and strict mypy
passed for 102 source files. No provider calls or engine construction occur in
presentation reads.

## Stage 2 gate

Sweep 1 replaced the raw default run panel with pack-defined outcome cards and
lazy Overview / Timeline & decisions / Technical evidence tabs. Removed browser
E1 constants and guessed scalar interpretation; generic packs retain useful
declared outcomes without unsupported comparative claims. Ten file-browser cases
passed. Sweep 2 checked navigation, selected-event headers, mobile layout and
source discoverability; fixed a run-panel nesting defect, stale run details after
scope changes and off-screen opened details. Three focused browser cases passed
after those fixes. Desktop/mobile screenshots were reviewed. Snapshot, series and
artifact requests are absent from the default overview; opening a timeline does
not fetch state or charts, and reopening loaded tabs performs no requests.

## Performance action audit

| Action | Necessary work and bound |
| --- | --- |
| Open run | Capture pinned view + overview response; includes run metadata, no duplicate run fetch |
| Open timeline | One bounded event page; no automatic snapshot/series reads |
| Select event | Exact event + requested inspection; preserves source commit and phase |
| Change time/perspective | One inspection request; identical concurrent reads are shared |
| Chart menu | Declared series metadata; no snapshot reads |
| Choose series / point | Read actual series / exact point; inspect only on explicit selection |
| Open technical evidence | Bounded metrics/files/lineage; load once per pinned run view |
| Next / first page | Same cursor-defining query limit; replace rendered page, do not grow DOM |
| Prompt / response | One requested artifact; bounded text preview, no repeated reads from its button |
| Download | One explicit artifact read, preserving source and byte budget |
| Filter run list | Discovery only when experiment/store revision is unchanged; preserve paired episode |
| Refresh | Acquire fresh state; invalidate cached presentation scope |
| Compare runs | Explicit potentially expensive recorded-history comparison, with existing record budgets |

PostgreSQL evidence filtering, ordering and pagination execute in SQL. Regression
coverage verifies at most page-size + one lookahead JSONB rows are fetched; view
validation never loads event payloads, and model binding checks never load commit
payloads. Scan budgets, stale revision rejection, cursor fingerprints and lineage
cutoffs remain enforced. These are work-volume guarantees, not a claim that every
dataset or remote server has the same latency.

## Cross-screen review: additional design iteration

The run cards and event view are clearer, but the review identified remaining
inconsistencies to resolve before final validation:

- The default run list still foregrounds raw arm IDs, commit counts and UUID
  fragments. Use pack condition labels and essential identity/status/time; retain
  technical identities in provenance.
- The comparison screen still begins with an unexplained raw metric table.
  Lead with what recorded differences were found and their times, without
  implying causal effects; put the raw audit behind a technical disclosure.
- A simulation horizon is an end time, not necessarily a duration when the start
  is nonzero. Label it accurately.
- Large exact integers can arrive as strings in the wire format. Preserve exact
  values in presentation instead of showing them as unavailable or rounding.
- Preserve sidebar scope indication after refresh and show single-run charts as
  recorded series rather than calling a lone run a baseline.


Stage 3 gate: 110 tests passed, 2 full E1 cases deferred to the final gate, in
396.06 seconds, plus 13 migration integration checks. File and PostgreSQL/MinIO
were both exercised. Evidence: `data/ui-stage3.xml`.

The cross-screen iteration implements condition names in discovery, accurate
planned-end labels, exact seconds entry, actor suggestions from recorded config,
sidebar scope persistence, and comparison findings before technical tables.
Comparison timelines no longer trigger hidden snapshot inspection. The last bug
sweeps cover mismatched metric scope, exact integer rendering, navigation races,
read-view isolation, cursor/page consistency and lazy network activity.


## Final review and validation

The final semantic sweep tightened generic metric scope matching and preserved
large exact integer values and seconds/microseconds round trips. The final
interaction sweep fixed a missing comparison disclosure attachment and preserved
sidebar selection across refresh. Repeated metric pages now reuse definitions
within the pinned run view. Shared UI code has no market/rumor scientific labels;
those remain in scenario plugins. Unexplained raw results remain available only
in technical evidence, and comparisons explicitly distinguish descriptive
recorded differences from scientific treatment effects.

Broad final gate: 149 passed, 2 browser failures in 582.55 seconds, plus 13
migration checks (`data/ui-final.xml`). Both failures were already-collected
old microsecond field locators after the controls changed to seconds. Both real
full-window scripted E1 summary cases and external installed-plugin tests passed.
The last frontend-only corrections occurred after E1 completed; a separate clean
browser gate covers the final source and the newly added exact-time/refresh test.
No paid live-provider experiment or z440 latency benchmark was performed.


Performance sweep 1 removed event-payload scans from view validation and commit
payload scans from model bindings, moved PostgreSQL paging/filtering into SQL,
and made snapshots/charts/prompts explicit reads. Performance sweep 2 audited
browser actions and repeat navigation: shared concurrent reads, reused pinned tabs
and metric definitions, retained summaries across run filters, and fixed cursor
limits while bounding displayed pages. Stage 3 correctness sweeps covered the SQL
cutoffs/filters/order and then stale views, inherited history, page transitions
and retry/navigation behavior. Regression tests verify these work bounds rather
than asserting a machine-dependent timing threshold.


Clean final browser gate: **28 passed in 329.96 seconds**, plus all 13 migration
checks, across file and PostgreSQL/MinIO. Command:

```
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/test_explorer_browser.py --basetemp=data/test-ui-browser-final --junitxml=data/ui-browser-final.xml -q
```

This includes both corrected timeline tests and new exact-time/refresh regressions.
Desktop/mobile screenshots of experiment results, timelines, run overviews,
comparisons and chart inspection were reviewed in `data/ui-evidence`. The final
reading order is coherent; no further layout defects were identified. Ruff,
mypy (104 source files) and `git diff --check` pass. Disposable services cleaned
up after both gates. The pre-existing untracked mockup is not part of this change.

## Vertical timeline visual audit — 2026-11-28

Audited recorded market learning runs, toy baseline/treatment comparison, the
experiment explanation, exact chart-point inspection and expanded raw evidence.
The layout matrix covers 1440, 1024, 768, 390 and 320 pixel widths for detail and
comparison views. Scenario text stress cases include long labels, unbroken values
and long prose. These are browser checks against local HTTP servers and stored
evidence, with a fake model adapter; they do not audit a deployed Z440 instance.

Findings and corrections:

- Long field labels could consume the detail grid and force values into a
  one-character column. Bounded label/value columns and wrapping now prevent
  this; phone-sized panels stack labels above values.
- Timeline selection was visually ambiguous. The selected card is highlighted
  and exposes pressed state; closing detail clears selection and returns focus.
- Scrolling expanded detail could hide its close control, and following links
  could retain an unrelated scroll offset. The close control stays visible and
  newly selected detail starts at the top.
- Applied versus edited time ranges were hard to distinguish. The loaded range
  is now stated alongside event counts, with explicit loading feedback. Cards
  are disabled while a replacement range loads, preventing stale selections
  whose detail would otherwise disappear when the response arrived.
- Recorded charts required point selection to interpret their scale. Added
  labeled value gridlines, units and endpoint times; the exact time marker still
  aligns with the selected point. Narrow screens scroll within the plot instead
  of shrinking labels or overflowing the page.
- The comparison repeated its interpretation warning. Detailed matching rules
  now sit under technical evidence, while the causal limitation remains visible.

Research assessment: appropriate for recorded-run inspection and descriptive
comparison. Baseline/treatment direction, exact time boundaries, agent observations
versus world state, absent evidence and incompatible comparisons remain explicit.
Scenario-defined experiment summaries supply domain outcomes; the generic UI does
not infer intent or scientific treatment effects. Raw IDs stay in technical views.

Remaining usability priorities: delivery cards without semantic projections are
still repetitive; enrich them through recorded publication links and pack hooks,
not guessed or globally hidden content. Filters and activity bands apply to loaded
pages only, as labeled. Large technical tables and charts can require horizontal
scrolling on phones. This is not a substitute for multi-seed statistical analysis.

Validation: initial audit gate passed all 8 workflows. The final chart/layout gate
passed 7 and exposed the stale-card timing issue above; after that fix all 4
timeline workflows passed again (46.17 seconds), including the failing retry flow.
Comparison, experiment explanation, large paged raw evidence and exact chart-point
inspection passed in the broader gate. Detail/label containment and comparison
control widths are checked at five viewport sizes. The expanded panel's close
button is verified in the viewport even after scrolling long content. Charts
retain exact point/marker alignment and scroll within their container on phones.
Ruff and `git diff --check` passed. PostgreSQL variants were excluded.

Screenshots were visually reviewed for trade detail, long content, comparison,
experiment explanation and labeled charts. They are saved locally under
`data/ui-evidence/audit-*`; generated evidence is ignored by Git. JUnit reports:
`data/ui-visual-audit.xml` and `data/ui-visual-audit-timeline.xml`.

### Repeat audit before commit

Repeated the responsive layout, expansion, selected-card, loading/retry and
comparison review. Expanded the chart regression to ordinary values, very large
values and a constant negative series. This exposed clipping of large numeric
axis labels; scientific notation now keeps those labels inside the plot while
point selection retains the exact recorded-value display. Added label-boundary
assertions and made the horizontally scrollable plot keyboard-focusable.

Validation: the complete file-backend explorer/activity browser suite passed:
24 passed, 24 PostgreSQL/MinIO variants deselected, in 213.77 seconds. Results are
recorded in `data/ui-repeat-audit.xml`. Refreshed desktop detail, 320-pixel expanded
content and flat-series chart screenshots were reviewed. Ruff passed and mypy
passed across all 107 source files. No scenario semantics were added to the frontend.

### Interpretability and task-based usability check

Checked the tasks: identify a trade and its dollar total; inspect the recorded
model input/output; inspect an agent's available observations; distinguish
publication from delivery; read initial/latest changes; compare baseline and
treatment; recover from a failed read without losing the timeline.

The largest fix in this check is delivery context. Its detail panel now surfaces
the linked publication and recipients immediately, with direct observation links.
The market pack supplies readable published market/account snapshots; the shared
UI only renders the supplied projection. Original event timestamps remain visible
and publication is not described as proof of receipt. No extra lookup is added:
this reuses the already-returned recorded publication.

The initial-delivery test also exposed misleading missing-view wording. Before
the first recorded decision view, the UI now says no agent view exists at this
boundary instead of implying that the pack lacks presentation support. It does
not reconstruct knowledge from a single delivery or display an expandable null
observation. Removed empty related-record disclosures and navigation advice that
referred to a nonexistent previous decision.

Assessment: useful for evidence-backed inspection and descriptive comparison,
but not yet friction-free for unfamiliar researchers. Remaining priorities are
whole-run filtering (current filters explicitly cover loaded pages), a more
discoverable chart entry point, and richer delivery headlines on the main feed.
These are usability limits, not evidence that the recorded results are invalid.
This was an automated task walkthrough and code review, not a user study.

Validation: final targeted gate passed 27 tests, with 5 PostgreSQL/MinIO variants
deselected, in 82.84 seconds (`data/ui-interpretability-final.xml`). The linked
publication screenshot was visually reviewed. The broader gate passed 28 tests; its
one new-test failure was an incorrect expectation of an initial agent view and
led to the missing-view wording correction. Comparison and experiment-summary
flows passed. Ruff and mypy (107 files) passed; no Z440 deployment was performed.

### Remaining usability fixes

- Replaced loaded-page filtering with server-side filtering before pagination.
  Counts and participant/category/space choices cover the entire selected range,
  including inherited history only through its checkpoint. Cursors are tied to
  the view and filter selection. The configured activity evidence budget produces
  an explicit error for oversized runs instead of incomplete results.
- Added Run charts directly to Overview and Timeline & decisions. Definitions
  and samples still load on request. Selecting a point reads the exact value and
  navigates the timeline to that time, without entering advanced inspection.
- Delivery cards now show the linked publication description and recipients.
  Headline recipient lists are bounded for readability. Pack-defined routine
  feed updates and their successful deliveries are restorable with the routine
  toggle; held, skipped and unrecognized deliveries are preserved.

Verification: 15 service tests passed, including filters finding an AI trade past
the first raw page, complete filter choices, cursor/filter binding, and inherited
checkpoint clipping. Nine existing browser flows passed; the added whole-run
filter/direct-chart navigation flow also passed. Ruff and mypy (107 files) passed.
Full integration gate: 70 passed, 42 PostgreSQL/MinIO variants deselected in
366.97 seconds (`data/ui-usability-final.xml`). The final confirmation-headline
and browser gate passed 18 tests, with 6 PostgreSQL variants deselected. Accepted
and rejected framework receipts now have explicit confirmation titles rather
than generic publication titles. Ruff, mypy and `git diff --check` passed.
