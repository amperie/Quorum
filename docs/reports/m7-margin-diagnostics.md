# Market diagnostics

> Recorded report retained as evidence, not recomputed by the documentation audit.
> Interpret its own configuration, source attribution and limitations; current
> interfaces and verification are indexed in [../README.md](../README.md).

Synthetic mechanism run; empirical realism is not established.

| Asset | Trades | Volume | Spread | Depth | No-trade fraction |
|---|---:|---:|---:|---:|---:|
| ACME | 1 | 10 | None | 0.88 | 0.96 |

Default frequency: 0.25

Full return series, inventory, impact, imbalance, cancellation and recovery data: diagnostics.json.

- Synthetic diagnostics only; no reference dataset, calibration or holdout validation.
- Quotes sampled on the simulation grid; depth covers configured displayed levels.
- Returns and turnover adjust integer splits, not dividends or delisting cash distributions.
- Impact is signed trade-to-trade movement, not a causal estimate.
- Recovery detects >50% depth drops; null recovery is right-censored, not zero.
- Inventory is privileged accounting output, never an agent or detector observation.
- Zero variance makes correlation undefined; null metrics are not favorable results.
