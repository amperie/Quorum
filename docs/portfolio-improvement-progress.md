# Portfolio reliability and efficiency

Implementation in seven sequential phases. Every phase requires two distinct
bug sweeps; results below record completed checks, not intentions.

1. Baseline: completed production results and accounting reconciliation.
2. Information and diagnostics: delivered limits, readable rejections, chart names,
   and snapshot-aware measurements.
3. Order management: configurable assistance and persistent-order policies.
4. Feasibility: deterministic agents with identical observation/action constraints,
   accounting oracles and configurable market conditions.
5. Model comparisons: matched conditions, optional delivered-feedback summaries.
6. Performance: bounded imports, idempotent recovery and honest phase ETAs.
7. Validation: live five-model smoke, end-to-end and browser evaluation.

## Accounting contract

For each agent/stock, U(q) = intercept*q - slope*q*(q-1)/2.
Realized gains in a valuation period are ending inventory utility minus entering
inventory utility. Cash transfers cancel in the closed, fee-free market. This is
also the sum of buyer and seller utility changes over executed trades.
Maximum allocation gains equal the optimal inventory utility minus entering
utility, respecting conserved supply, lot sizes and position caps. This is an
allocation upper bound, not a guarantee of executable gains under cash, order,
information or decision-time constraints. Do not label it fully feasible gains.
Periods close before preference changes; revaluation earns no trading gains.
Overall allocative efficiency is 100 * sum(realized gains) / sum(maximum gains).
Zero opportunity is undefined and negative gains remain negative.

## Validation evidence

Phase 1: all ten production runs completed. Efficiency by seed 0–9:
2.13, 8.08, 13.81, 3.44, 8.20, 3.82, 8.79, 10.89, 9.39, 14.54 percent.
Sweep A reconciled all ten diagnostic numerators/denominators against allocation
artifacts. Sweep B checked utility, lot-grid exhaustive optimization, resale,
negative gains, revaluation and weighted periods: 13 tests passed (158 seconds,
including the 100-round preprocessing regression). Baseline results are unchanged.

Phase 2 sweep A: delivered rules, private preference isolation, information-space
quote diagnostics and portfolio prompt extraction passed. Sweep B: eight integration
tests passed, including delayed private news, replay, position reservations and
revaluation. Fixed the new snapshot's timeline recognition. Historical chart
labels receive a display alias without changing recorded values.

Phase 3 sweep A: five focused tests passed, including optional assistance,
expiry releasing reservations and deterministic policy execution. Sweep B found
and fixed expiry ticks not recurring, a snapshot registry type mismatch and a
feedback receipt field mismatch. Expiry is opt-in, evaluated at round boundaries
against the original arrival time; unchanged GTC behavior remains the default.

Phase 4 sweep A: seven accounting tests passed, including 50 exhaustive randomized
allocation oracles and an independent sum of both sides' executed trade surplus
(13,000 minor units). Sweep B checked fixed supply, lot grids, position reservations,
zero denominators and negative utility. A full 100-round exploratory deterministic
benchmark was stopped after its code was superseded; it is not reported as a result.

Phase 5 sweep A: all six matched-seed conditions validate before any provider calls.
Sweep B: assistance is opt-in, uses only delivered own values/book/account/receipts,
and leaves routes and recipient isolation unchanged. Feedback summaries cover the
last six delivered receipts, not an unrestricted memory or access to researcher data.
The local live smoke completed all 20 decisions across five models without retries
or rejected commands. It made no trades, so it is not efficiency acceptance evidence.

Phase 6 sweep A: 22 local bundle/progress checks passed. Sweep B: 24 checks passed
against disposable PostgreSQL/MinIO, including integrity and idempotent imports.
An expanded run of 31 tests subsequently passed on both backends, including
bounded concurrent transfers, real Ray, and browser charts/diagnostic drill-down.
Initial sandbox hard-link failures were environment restrictions; the same checks
passed with the required filesystem access. No integrity checks were removed.

Phase 7 sweep A: broad market regression passed 348 tests; final accounting,
configuration, end-to-end and browser checks passed 23 tests (two backend variants
already covered above skipped). Ray/progress checks passed 50 tests, plus the
failed-import preview/retry regression. Sweep B inspected desktop/mobile charts,
diagnostic evidence and provisional import behavior. Both experiment and per-run
views expose Allocative efficiency. Frontend checks/build and 22 frontend tests
passed; Python lint and type checks passed. The final production config validates
ten seeds, ten agents, five models and 100 rounds before any paid calls.

The deterministic fixture initially exposed quotes outside the exchange collar.
Delivered private snapshots now include exact bounds; reference quotes respect
them. Six focused rules/identity checks passed, including identical economic state
under canonical and incremental Merkle identities. Paired eight-round ten-agent
benchmarks produced identical 40 trades, zero rejections and 80.5556% efficiency
(72,500 realized / 90,000 maximum allocation gains). A small reference fixture
exceeds 90%; neither result establishes 90% for the live models or a full study.
Superseded 20- and 100-round exploratory benchmarks were stopped, not reported.
The production config opts into the existing incremental Merkle identity; no
isolated wall-clock speedup is claimed. Deployment is gated on another live
five-model smoke on z440 before launching the ten-run batch.

## Usage and interpretation

`qm configs/market/market_portfolio_improved_10x100.yaml --live` runs ten seeds,
100 rounds and the same five-model mix with assistance and five-round expiry.
`market_portfolio_comparison.yaml` defines six conditions over three matched seeds
(18 runs); it is not automatically launched. The slower-news condition changes
economic timing explicitly. The stronger-model condition uses GPT-OSS for all agents.

`python scripts/portfolio_benchmark.py --rounds 20 --seed 0` uses no model calls.
`python scripts/portfolio_live_smoke.py` makes 20 initial live decisions and bounded
retries. A compatible smoke does not establish high allocative efficiency.

Import I/O concurrency is `storage.artifacts.import_workers` (default 4, maximum
16). Metadata is fetched in a single selection; file imports remain serial.
Import summaries are explicitly provisional and excluded from charts until full
evidence is committed. Full evidence publication remains atomic and retryable.

Allocative efficiency is the existing opportunity-weighted ratio with a clearer
chart name, not a new wealth ratio. Maximum gains optimize holdings within each
valuation period. They exclude financing, price collars, limited decision slots
and information restrictions. Therefore they are an allocation upper bound, not
a promise that a sequence of exchange orders can achieve the optimum. Changing
the benchmark to make percentages larger would invalidate the comparison.
