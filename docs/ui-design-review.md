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
