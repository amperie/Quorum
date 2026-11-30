# Randomized scripted trading and allocative efficiency

This is an opt-in extension of the existing market pack. Run the complete example:

```powershell
q configs/market/market_allocative_efficiency.yaml
```

For ten seeded repetitions (42–51), use
`q configs/market/market_scale_10x100_experiment.yaml`. Its base configuration
is the private-value example above. The older `market_scale_10x100.yaml` is
a separate three-symbol liquidity example without private-value schedules;
its recorded trades cannot establish allocative efficiency. Such runs display
"Not configured" and still offer price and volume charts. When no featured
chart is available, the UI displays the first two series declared by the pack.

The runnable example now has **ten agents and 100 one-second decision rounds**
(rounds 0–99): five scripted buyers and five scripted sellers trading ACME.
Each agent has a display name, description and metadata covering its role,
purpose, schedule, pricing, capacity and information access. These are UI profile
fields; private numeric valuations remain in the owner-only information spaces.

Each seller posts one share at rounds 0, 5, …, 95; each buyer submits an IOC order
at rounds 1, 6, …, 96. All 200 scheduled orders independently randomize around
10000 cents by ±5 cents. Matching can occur across any eligible buyer and seller.
Each seller starts with 20 shares; each buyer has 250000 cents. Each agent has
20 marginal valuation entries, with declining buyer values and increasing seller
costs. Before private-value randomization, maximum gains are 20200 cents;
each seeded run recomputes the benchmark from its realized values. Final quiet rounds allow
the recorded efficiency curves to include all executed trades.
Feed snapshots include only the most recent trade/completed order (`history_limit:
1`), avoiding repeated historical payloads over 100 rounds. All active orders,
the full trade ledger, and efficiency accounting remain intact.

The original two-agent example is retained only as the regression fixture
`tests/market/fixtures/efficiency_two_agents.yaml`. Historical validation results
below refer to that fixture unless explicitly labeled ten-agent acceptance.

## Phase 1: randomized quotes

```yaml
policy: scripted
params:
  price_randomization:
    enabled: true
    range_minor: 5
  orders:
    - decision_index: 1
      symbol: ACME
      side: buy
      quantity: 1
      price: 10000
      time_in_force: IOC
```

The baseline is each scripted order's `price`, not the last transaction price.
The default radius is **5 absolute price minor units**, as requested: with USD
integer-cent prices, baseline 10000 means $100 and the allowed interval is
9995–10005 ($99.95–$100.05). Set `range_minor: 500` for ±$5. This is not a
percentage. Randomization defaults to disabled to preserve existing scripts.

Each scheduled order draws uniformly from valid positive tick prices inside that
inclusive interval, using the existing seeded agent decision RNG. Both buying
and selling are supported. Quantity, schedule, side, and time-in-force remain
unchanged. A band containing no valid tick is rejected before execution. Exchange
collars and cash/inventory checks still apply; the feature does not guarantee fills.

## Phase 2: true private values and the benchmark

The standard experimental-double-auction efficiency measure is realized total
surplus divided by maximum possible total surplus. See Vernon L. Smith (1982),
*Markets as Economizers of Information*, pp. 168–169:
[original paper](https://bpb-us-w2.wpmucdn.com/u.osu.edu/dist/8/36875/files/2023/06/Smith-Markets-as-economizers-of-info.pdf).

For each executed unit with buyer value v, seller opportunity cost c, and price p:

- Buyer surplus = v − p.
- Seller surplus = p − c.
- Total gains = (v − p) + (p − c) = v − c.

Multiply by the shares in that marginal lot and accumulate over executed trades.
Transaction prices change the distribution of gains, not their combined total.
For each asset, sort all buyer marginal values descending and seller marginal
costs ascending. Pair them until no positive difference remains:

```text
maximum_surplus = sum_assets lot_size * sum_k max(0, sorted_buyer_value[k] - sorted_seller_cost[k])
realized_surplus(t) = cumulative_buyer_surplus(t) + cumulative_seller_surplus(t)
allocative_efficiency_percent(t) = 100 * realized_surplus(t) / maximum_surplus
```

The denominator includes untraded profitable opportunities. Summing signed
price/value differences alone gives surplus, not efficiency. Assets share one
currency; the aggregate ratio uses sums of surpluses, not an average of asset
percentages. It is a theoretical supply/demand benchmark, not an optimizer of
latencies, order sequencing, exchange collars, or quoted-price restrictions.

Configure explicit reservation schedules independently of quotes and beliefs:

The ten-agent, 100-round example enables
`private_value_randomization: {enabled: true, range_percent: 5}` under
`scenario_params`. This draws one uniform multiplier between 0.95 and 1.05
per agent/asset schedule at run initialization. Values are rounded to integer
minor units within the percentage bounds; marginal ordering is preserved.
The run seed and episode determine the draws independently of quote randomness.
Values stay fixed throughout the run, with no cumulative drift or round resets.
The default range is 5%; randomization is disabled unless enabled explicitly.
Both baseline and sampled schedules must satisfy funding and inventory checks.
The configuration retains baseline values; recorded setup, state and private
observations contain the realized values used by the efficiency calculations.
Scripted quotes do not adapt to these values, so negative surplus is possible.

```yaml
scenario_params:
  private_values:
    - account_id: buyer
      symbol: ACME
      side: buy
      values_minor: [10100, 10090]
    - account_id: seller
      symbol: ACME
      side: sell
      values_minor: [9900, 9910]
```

Each entry is a **per-share value for one lot**, consumed in trade-execution order.
Buyers' marginal values must be non-increasing; sellers' costs non-decreasing.
The broker limits executed plus outstanding quantity to the configured schedule,
including replaces and dormant orders. Each account has at most one side per
asset, so resale and double-counted capacity cannot inflate measured gains.
Missing schedules cannot be inferred from quotes, last prices, or noisy
fundamental signals. Unconfigured sides are rejected in this opt-in mode.

The initial supported benchmark is one stationary session: fixed assets and
private values, fully funded buyers, sufficient seller inventory, no lending or
margin, zero fees, and immediate settlement. Corporate actions and fundamental
shocks are rejected with this mode. These constraints make the stated benchmark
well-defined; other market configurations still work without private-value mode.
The schedules do not reset at calendar boundaries. Buyers must have initial cash
covering all scheduled reservation values across assets. Loss-making quotes can
still exhaust cash or reduce gains; they are not silently made rational.

No trades with positive potential gains means 0% efficiency. Zero maximum surplus
makes the ratio undefined (`null` plus a reason), not 100%. Loss-making trades
remain signed; negative efficiency is possible and is not clipped. If the ratio is
undefined, the final numeric scalar is absent from the generic scalar index;
`metrics.json`, the efficiency artifact, and round metrics retain the reason.

## Information spaces

The example explicitly connects:

```text
world (system only)         -> public (buyer and seller)
buyer_source (system only) -> buyer_private (buyer only)
seller_source (system only)-> seller_private (seller only)
```

`scenario_params.information_space_feeds` binds the market's publishers to source
space IDs. The topology and routes live in `engine.information_spaces`. All market
public snapshots, account snapshots, private-value schedules, and fundamental
signals use `core.space_write` in this mode. There is no parallel legacy market
feed. Framework command receipts remain framework feedback.

Source spaces must be distinct system-writable world spaces. Private feed routes
cannot reach any other reader. Agent-writable destinations and outside injection
routes are rejected. Agents consume only delivered projections from the validated
feed spaces; world sources and other agents' values stay out of their views.
The researcher can inspect original records and compute welfare centrally.
Put latency on route `delay` transforms; legacy feed-latency settings must be zero
when space feeds are enabled. Existing delay/redact transforms are respected;
a redacted snapshot cannot be silently replaced with its clean original.

## Phase 3: recorded outputs and inspection

- Final metrics: allocative efficiency, realized gains, maximum gains, buyer and
  seller surplus. Legacy MarketMetrics/MarketSetup record layouts stay intact;
  enabled runs use separately registered record types.
- Round metrics: cumulative measurements before that round's actions execute,
  with source event links and an expected efficiency band of 0–100%. That band is
  a diagnostic range, not clipping. The UI discovers and plots these records.
- `allocative_efficiency.json`: fixed denominator, per-agent totals, per-trade
  quantity-weighted buyer values/costs/surpluses, and a cumulative point after every fill.
- `allocative_efficiency.csv`: auditable transaction ledger with cumulative gains
  and percentage. Multiple fills at the same timestamp retain separate trade IDs.

Round curves are decision-boundary measurements. They need not include a fill
occurring after the final decision; the trade ledger and final metric do.
The implementation is pack-owned; generic execution/storage/UI contracts are
reused. No model API calls are required for the scripted example.

### Two efficiency charts

Opening **Show recorded charts** displays both efficiency charts together:

- **Cumulative allocative efficiency**: cumulative realized gains divided by the
  original full-run maximum gains, times 100.
- **Allocative efficiency · last time slice**: gains in the preceding completed
  decision interval divided by maximum remaining gains at that interval's start,
  times 100. Each point shows one interval, not a moving average or a difference
  between cumulative percentages. The remaining benchmark re-sorts unconsumed
  marginal schedules, retaining profitable opportunities that did not trade.

The interval is `[time - decision_interval, time)`, clipped to simulation start.
Trades exactly at the end timestamp belong to the following interval. The first
point is unavailable because no interval has completed. A slice with no trades
is 0% when positive opportunities remain; an exhausted/zero benchmark is
unavailable. Negative gains are retained. This is an explicit conditional
time-slice adaptation of the standard surplus ratio, not a second full-run
efficiency definition. Slice percentages should not be added together.

Both charts retain source-event links, missing-value markers, range filtering,
and keyboard point selection. Existing recordings without the new slice metric
are not backfilled; run a new simulation to record it. Private valuations still
travel through the configured private information spaces; the measurements are
researcher-only. The decision-boundary/final-fill limitation above still applies.

## Phase review record (2026-11-29)

1. **Randomized scripts**
   - Sweep 1: checked seeded repeatability, buy/sell symmetry, the disabled path,
     and preservation of scripted timing/quantity. Corrected a test that tried to
     mutate frozen configuration.
   - Sweep 2: checked positive-price/tick bounds, zero radius, invalid types, and
     bands without a valid tick. Replaced the initial percentage assumption with
     the user's absolute-unit choice and reran the affected tests.
2. **Private values, allocation and information spaces**
   - Sweep 1: checked the buyer/seller surplus identity, quantity weighting,
     unmatched capacity, zero denominator and loss-making trades.
   - Sweep 2: compared the theoretical maximum to exhaustive assignments over
     randomized small markets; checked outstanding-order/replace/cancel capacity,
     private-route leakage, delayed delivery without a legacy bypass, and record
     codec compatibility. Corrected test accessors and strict typing findings.
3. **Outputs and integration**
   - Sweep 1: checked per-fill CSV/JSON reconciliation, final vs round boundaries,
     explicit missingness, agent-private state facts and deterministic replay.
   - Sweep 2: checked source-event links, negative ratios without clipping,
     legacy record shapes, and stale snapshot ordering across delivered spaces.
     Policies now choose the latest snapshot by publication time/revision.

Focused phase gate: 70 tests passed. Broad regression gate: 571 passed, one remote
storage case skipped because no service configuration was supplied; the final
service-backed gate explicitly includes that case. Ruff and mypy (118 source
files) passed. Sandbox temporary-directory failures were rerun outside the sandbox.

The first final service gate passed 37 cases and failed two new browser assertions
that incorrectly expected a chart before opening/selecting it. The browser test
was corrected to perform those UI actions; the corrected four-case market
acceptance gate passed on both backends (115.97s), with 13 migration checks.
Desktop screenshot review then corrected generic benchmark wording and gave each
metric its own precise explanation; a final focused rerun verifies those labels.
All verification uses disposable stores and scripted agents, with no paid calls.

Final acceptance after the presentation correction: all four market
storage/API/browser/replay cases passed on file and PostgreSQL/MinIO in 118.74s,
with all 13 migration integration checks passing. The two corrected browser cases
complete the original 39-case end-to-end scope (37 already passed); these counts
overlap, so they must not be summed as independent tests. Disposable containers
were stopped. Desktop metric cards and the nine-point efficiency chart were
visually inspected; the mobile viewport overflow assertion passed.

Original two-agent fixture, seed 7: four one-share trades; buyer surplus 344 cents, seller surplus
336 cents, realized gains 680 cents, maximum gains 1040 cents, efficiency
65.38461538461539%. Those are this scripted example's results, not a calibrated
claim about market behavior. Concurrent time-formatting UI edits were preserved.

### Dual-chart follow-up validation

- Metric phase, sweep 1: verified half-open boundaries, initial missingness,
  consumed schedules, and remaining-capacity denominators. Sweep 2: verified
  losses, lot weighting, exhausted benchmarks, and information-space regressions.
  The metric/output gate passed 22 tests; round-metric, space, time-display and
  volume-display regressions passed 29 tests. Targeted Ruff and mypy passed.
- UI phase, sweep 1: confirmed both nine-point charts appear together, with
  accessible headings and no mobile page overflow. Sweep 2: corrected initial
  timeline-range inheritance and retry duplication; verified ranges before and
  after opening charts. Desktop and mobile chart screenshots were inspected.
- Final end-to-end gate: four storage/API/browser/exact-replay cases passed on
  file and PostgreSQL/MinIO (120.65s), plus 13 migration checks. Slice values were
  independently reconciled against the example's trade ledger. Disposable
  containers were stopped. Concurrent scenario-UI work was preserved.

### Ten-agent / 100-round acceptance

The runnable configuration was expanded in place; the old two-agent case moved
to a test fixture. Configuration sweep 1 checked all ten profiles, private-space
ownership and 100 decision rounds. Sweep 2 checked 200 scheduled orders, absolute
randomization, cash/inventory capacity and the final quiet measurement rounds.
Focused metadata, information-space and original-fixture tests: 14 passed; two
PostgreSQL-specific cases skipped without a remote service configuration. Ruff
passed for the changed tests.

Integration sweep 1 exposed costly repeated feed history; `history_limit: 1`
keeps snapshots compact while retaining full audit ledgers. Integration sweep 2
executed the full configuration through the CLI into a disposable file store:
100 rounds, ten described agents, 60 trades, 12972 cents of realized gains out of
20200 possible, and 64.21782178217822% efficiency. Both UI series returned 100
source-linked points; final cumulative efficiency matched the ledger. No model
calls occurred.

Performance remains a limitation: the run reported 1861.2 seconds total, including
778.0 seconds in storage. Repeated parsing of the large file-store ingestion
journal also slowed verification. The completed test store was compacted using
the existing storage API, and post-run assertions resumed against that unchanged
recording. The full-size acceptance helper now compacts before querying it.
All full-size CLI, metadata, ledger and chart/API assertions passed. The optional
full-size replay was stopped during evidence verification because of its cost;
it did not complete and is not claimed as verified. Exact replay of the preserved
two-agent fixture passed in the focused regression gate. The new scale test
checks CLI through UI API; it does not repeat the expensive full-size replay.
