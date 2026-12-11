# Market trading summary

The run Summary view combines symbol price, executed volume, a selectable recorded
metric, and agent ownership swimlanes. Full-history runs expose it in Overview.
The metric defaults to allocative efficiency when that series was recorded.
The symbol selector, round range, and shared cursor align all four displays.
Selecting a chart point can focus the timeline on its round.

Circles show economic inventory **after** an execution, including unsettled trades.
Horizontal segments show intervals with positive holdings; they do not identify
individual share lots or apply FIFO. Directed transfers identify seller, buyer,
and executed quantity. Both endpoints show the remaining/resulting inventory.
Initial inventory, previous trades outside the visible range, and partial sales
are included. Hiding an agent removes its lane, not its trades from accounting.

Nearby trades and decisions are grouped without changing their recorded times.
Grouped holdings show inventory after the group's final execution. Opening a
group lists its individual records. Curved arrows connect each seller/buyer pair
within the group, labeled with the total shares sold in that direction. Opposite
directions are kept separate, not netted. Selecting an arrow opens the matching
execution or its list of executions. The folded trades table provides another
accessible route to individual executions. Diamond markers inspect decisions,
including decisions that submitted no order.

Transfer lines start hidden. **Show transfer lines** displays all connections
between visible agents at low opacity. Hovering or keyboard-focusing a trade
circle or grouped box always reveals its incoming and outgoing connections at
full opacity, including when the toggle is off. Connected holdings markers are
highlighted too. Clicking a marker or visible connection still opens details.

Decision-marker hover/focus previews show submitted actions (Hold, Buy, Sell,
Cancel, Replace, or Message), quantities and prices. The grouped-decision dialog
shows these summaries beside each detail button. Executed quantities appear only
when the recorded order links support them; a submitted buy is not labeled a fill.
Failed turns are not labeled Hold. For legacy imports, previews lazily read the
saved decision batch at that boundary, verify the actor/index, and reuse its
content across agents. Missing or ambiguous evidence is labeled unavailable.

Trade details show price, quantity, counterparties, before/after holdings, fees,
and decisions linked through the executed order IDs. Decision panels show
submitted actions and model attempts. Expanding an attempt loads readable system
and agent prompts, conversation history, and the recorded response. Complete
data remains folded. These are recorded decisions/responses, not a claim to
recover an agent's internal reasoning or prove why a trade happened.

## Existing runs and accuracy limits

New publications include compact market transfer and decision records. Existing
critical-only imports use their retained trade events and model-call metadata.
Their order-to-decision links may be unavailable; the UI never substitutes a
nearby model call. Re-running a simulation is unnecessary to inspect those old
transfers. Legacy critical backfill remains supported.

Inventory accumulation is disabled for corporate actions, customer endowments,
margin/stock lending, and branch projections without complete inventory history.
Transfers remain inspectable, with inventory shown as unavailable. Price charts
use the recorded market price series. Volume is the sum of executed shares, once
per trade, grouped by recorded round (or timestamp when round boundaries are
unavailable). Recorded metrics retain their definitions and display units.

## Framework and pack boundary

`GET /api/v1/runs/{id}/run-summary?view=...` validates the pinned read view and critical
publication, pages indexed metadata, and enforces 25,000-record and 8 MiB limits.
It performs no archive reconstruction or model calls. Prompts are retrieved
separately through the existing lazy critical-content API.

The optional `ScenarioPlugin` interfaces are:

- `analysis_records(engine)`: compact, pack-namespaced projections.
- `summary_record_kinds()`: pack record kinds needed for the summary.
- `summary_event_types(records)`: optional compact event inputs, including legacy fallbacks.
- `run_summary(config, records)`: pure pack-owned presentation/accounting, with a renderer key.
- `requires_custom_legacy_projection()`: defaults to requiring a custom backfill
  when a pack overrides `analysis_records`. A pack may return false only when its
  remaining legacy records still support an honest, reduced presentation.

Market accounting lives in `quorum.packs.market.run_summary`; the market renderer
lives in `frontend/src/packs/market`. The generic React shell only loads the
envelope and dispatches its renderer key. Other packs can supply their own hooks
and renderer without market concepts in storage or experiment configuration.

## Performance and validation

Price and metric requests are bounded to 500 points. Prompts load only after
opening an attempt; the summary does not reconstruct snapshots. Lane markers are
grouped and bounded, with an explicit narrow-range message above 2,000 estimated
markers. Mouse movement updates shared cursor lines once per animation frame
without rebuilding the lane tree. The chart and lanes share one horizontal
scroll container on narrow screens.

Regression coverage includes recorded order links, inventory conservation,
partial sales into existing inventory, unavailable legacy links, branch source
boundaries, legacy import/backfill, and browser checks for cursor alignment,
round filtering, agent filtering, prompts, mobile overflow, keyboard activation,
and use after archive materialization. Screenshots are generated under
`data/validation/market-summary/`.

### Implementation audit — December 10, 2026

The three phases each received a bug sweep and browser validation. Fixes included
action-payload field collisions, projection commit offsets, next-round leakage,
legacy backfill compatibility, overlapping grouped labels, and redundant holding
segments. Final checks passed: Python accounting/import/content regressions,
targeted mypy and Ruff checks, frontend type/lint/build checks, 34 frontend tests,
and end-to-end desktop/mobile browser tests. The UI audit also exercised a
synthetic 100-round, 10-agent, 1,000-decision, 300-trade fixture, grouped drill-down,
and fallback to the timeline for packs without a summary renderer.

These are local validations with recorded fake-model simulations, not a new
Bedrock experiment or a Z440 deployment benchmark.
