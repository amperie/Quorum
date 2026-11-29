# Run workspace usability audit — 2026-11-29

The previous layout moved overview, charts and activity between tabs. Separate
time controls could disagree, the full-run/window distinction was easy to miss,
and the shared renderer contained market-specific chart and agent-column choices.

Implemented:

- Stable Overview, Timeline & decisions, Charts, pack-named Outcomes, and
  Technical evidence views. Shared controls stay above the tabs.
- Explicit full-run or selected-window bounds in seconds; histogram zoom,
  zoom out, previous range, and full-run reset. Saved range survives reload.
- Shared participant, cohort, subject, category, space and routine-event filters
  for overview counts, agent counts, timeline and outcome rows. Count bubbles
  retain alternative category counts before the selected category is applied.
- Chronological outcome table with pack-owned fields and exact interaction
  drill-down. Market selects executions; proposals and settlement remain distinct.
- Sortable agent columns for event involvements, first/last activity and categories
  supplied by event presentations. Zero-activity configured agents remain visible.
- Pack metadata selects featured charts, outcome events, subject labels and
  domain attention thresholds. Shared code no longer extracts market payload
  symbols/prices or hard-codes market chart keys and Trade/Decision columns.
- Compact horizontally scrollable time bands on mobile; text-only pack rendering.

Scope is explicit: charts inherit the time window, but aggregate recorded series
are not recomputed for an agent/cohort/category. Full-run metrics, state comparisons
and raw files retain their recorded scope. A pack must supply appropriate series
before per-agent financial curves can be offered. Cash, inventory, fees, fill rate
and realized surplus are useful future pack-defined agent columns; event counts
cannot establish those quantities.

Validation uses recorded market and toy runs, local HTTP/Chromium and the file
backend. No paid providers, remote deployment, or PostgreSQL/MinIO acceptance is
claimed. The focused acceptance suite passed 53 cases (11 remote variants
deselected); Ruff and mypy passed across 118 source files. Screenshots were reviewed
at 390px, including time scope, count bubbles, stable tabs and technical evidence.
Existing-browser regression coverage completed across the initial runs and
targeted corrections: 14 activity/scale/efficiency cases and 21 explorer cases.
The final navigation/chart rerun passed all four affected cases; the shared-scope
and persistence rerun passed five cases. Legacy assertions were updated for the
new tab locations and the existing zero-time display format.

These sweeps also found and fixed two interaction races: clicking old rows while
a shared filter was applying, and initial overview completion overriding a tab
chosen during loading. Applying filters now marks dependent views busy/inert;
initial tab selection happens before asynchronous loading. Ruff, mypy (118 source
files), and `git diff --check` passed after the fixes. This is targeted acceptance,
not a full-project or remote-backend test run.
