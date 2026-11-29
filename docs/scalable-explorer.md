# Exploring larger experiments

The explorer starts with summaries and retrieves individual evidence on demand.
All views describe recorded evidence; browsing never runs a model or simulation.

## Run the larger learning case

From an activated Quorum environment in the repository:

```powershell
q configs/market/market_scale_10x100.yaml
```

This profile has 10 agents, 100 decision rounds (indices 0–99, one per simulated
second), and three symbols: ACME, BETA, GAMMA. Two market makers supply liquidity;
eight scripted traders form four seller/buyer pairs. Every five rounds the sellers
offer two shares and the buyers cross those offers one round later. Symbols rotate
between cycles. There are 160 scripted order submissions and additional maker
orders. There are no model calls, fees, borrowing, or settlement delays.

Each agent starts with $100,000 and 500 shares of each symbol. Total initial cash
is $1,000,000 and each symbol has 5,000 issued shares. These totals must be conserved.
Expected scripted activity is four two-share trades per cycle over 20 cycles:
80 trades and 160 traded shares. The initial reference prices are $100, $50, and
$200. This is an order-flow and UI exercise, not a calibrated market model.

The first high-churn probe used noise/fundamental/momentum policies and was stopped
before completion. The final learning profile retains all requested agents,
rounds, and symbols while making its expected trading sequence inspectable.
It does not establish capacity for arbitrary high-frequency workloads.

## Navigate the UI

- **Experiment:** arm status counts and recorded seed coverage, outcome mean,
  sample SD, observed minimum/maximum, and representative/lowest/highest run links.
  The chart's range is variation across recorded runs, not a confidence interval.
  Matching-seed differences are descriptive; configuration equivalence and causal
  effects are not inferred. Duplicate seed results in an arm are excluded from
  that metric's statistics. Failed/incomplete/missing outcomes remain visible.
- **Run:** 40 time bands summarize event counts. Click a band to zoom; use
  **Full run** to reset the range. Select a policy or information-access cohort,
  search agents, choose an agent, or filter a trading symbol. Agent tables show
  20 entries per page. Counts represent event involvements, not profitability.
- **Linked evidence:** the selected agent/cohort/symbol and time window filter
  the activity feed on the server. Charts follow the time range; selecting a
  chart point focuses its decision interval. World price charts remain world
  series, not agent-specific prices. Selection survives tab changes and refresh.
- **Attention:** rejected actions, policy issues, hold records, successive
  selected trade-price moves of at least 1%, and failed model attempts. These
  explicit rules identify evidence to inspect, not causes. Price comparisons
  begin inside the selected window. Model failures are shown in the all-symbol
  view because a failed response need not identify an asset. The list shows the
  first 30 records and reports the total.
- **Details:** event selection opens the existing evidence panel with decisions,
  inputs, orders, outcomes, and recorded model responses. Raw evidence remains
  collapsed. Account/world-state changes also load only when expanded.

Times are displayed to one decimal place. Stored microseconds and query inputs
retain full precision, so nearby events can share a displayed label while their
identifiers and ordering remain distinct.

## Bounds and operational limits

The server scans pinned evidence in storage pages and caches compact event
projections for up to three pinned views, each with at most 10,000 events.
Overview and activity filters reuse this index without rereading raw events.
Larger recordings still stream within the configured scan budget and are not
cached. Cached responses still validate the view and enforce scan limits.
The publication lookup retains presentation metadata so late deliveries remain
correctly classified. This is an in-memory cache, not a persistent index or a
constant-time query implementation.

The server returns at most one activity page and a bounded set of time bands.
Activity pages replace the prior page, preventing unlimited DOM growth.

The configured scan budget is enforced. Experiment summaries accept up to 1,000
runs and capture evidence in batches within the configured read-view limit.
Oversized or concurrently changed queries fail explicitly; they are not reported
as complete summaries. The existing advanced inspection has its own record
budget and may require narrower windows. Large recorded agent views can still
make simulation, recording, and inspection expensive.

## Phases and verification

1. **Server summaries:** first sweep covered bin totals, cohort membership,
   symbol/participant filters, pagination direction, and lineage; second covered
   cursor bounds, scan limits, authentication, and mutation detection. Removed
   an unsafe publication-cache eviction that could misclassify late deliveries.
2. **Run UI:** first sweep covered zoom, filtering, persistence, and one-decimal
   formatting; second covered mobile layout, lazy evidence, existing timeline
   branches, and chart navigation. Removed a duplicate initial activity scan.
   Integration follow-up fixes reuse the compact index, synchronize filters
   after initial activity loading, preserve selected symbols in empty ranges,
   and retain measurement explanations and round links through linked chart zoom.
3. **Experiment UI:** first sweep checked statistics and arm/seed totals; second
   checked duplicate seeds, sample SD, missing coverage, revision changes, and
   mobile browser behavior. Metric definitions, source/runtime, model settings,
   and horizon separate incompatible aggregations.
4. **Scale case:** first sweep checks the 100-round schedule, 10 agents, 160
   scripted orders, and share supply. Second runs the first 10 rounds and checks
   eight expected trades across all symbols and cash/share conservation.

The full acceptance test runs `q`, reads saved results, opens the real browser,
filters the large recording, waits for the filtered response, verifies every
returned event's agent/symbol/time range, checks chart synchronization, captures
desktop/mobile screenshots, and verifies exact replay. Run it with:

```powershell
pytest tests/test_large_market_e2e.py -q
```

Successful acceptance writes `data/ui-evidence/scale-acceptance.json` and
`scale-run-desktop.png` / `scale-run-mobile.png`. These are local, ignored artifacts.
The regression suite is in `test_overview.py`, `test_experiment_overview.py`,
`test_scale_browser.py`, and the existing explorer/presentation tests.

### Integration verification · November 28, 2026

- Combined overview, timeline, experiment, browser, presentation, and scale-profile
  sweep: 65 passed (23 PostgreSQL/MinIO cases deselected).
- Follow-up browser sweep, including empty-range symbol retention and reload:
  3 passed (3 PostgreSQL/MinIO cases deselected).
- Follow-up server, experiment-statistics, and scale-mechanics sweep: 9 passed.
- Broad repository sweep: 877 passed, 71 remote-backend skips, 20 subtests passed.
  Its six failures were in the additional activity-browser tests: chart zoom
  invalidated measurement drilldown, and older assertions expected precise time
  labels, appended pages, or eagerly loaded state. After repair, all nine local
  activity-browser tests passed, including the chart and paging regressions.
- Second complete browser sweep after that repair: 33 passed, with all 33
  PostgreSQL/MinIO variants deselected. No local browser failures remain.
- Ruff and mypy checks on the changed Python services passed; `git diff --check`
  passed.
- Final strict local acceptance after the chart repair: 1 passed in 1,148.83
  seconds, including exact replay. Run `b6acb1f4-250b-43ae-ba71-ad7e18d8c8d5` recorded
  2,645 events, 80 trades, and 160 shares across 10 agents, 100 rounds, and three
  symbols. Simulation/recording took about 8.4 minutes; full acceptance took
  about 19 minutes while other tests were running. These are observations, not
  performance guarantees.
- Browser acceptance verified three BETA events involving `trader_1` between
  60 and 70 seconds and synchronized chart controls before capturing desktop
  and mobile screenshots. Both screenshots were visually inspected.

PostgreSQL/MinIO integration requires a disposable `--remote-config`; local
results do not claim that remote backend was exercised.
