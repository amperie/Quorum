# Market sensitivity probes

> Recorded report retained as evidence, not recomputed by the documentation audit.
> Interpret its own configuration, source attribution and limitations; current
> interfaces and verification are indexed in [../README.md](../README.md).

One seed, paired initial state, one changed factor per variant. Descriptive only; no calibrated realism claim.

| Variant | Status | Trades | Default frequency |
|---|---|---:|---:|
| baseline | completed | 7 | 0.0 |
| depth | completed | 7 | 0.0 |
| noise | completed | 12 | 0.0 |
| latency | completed | 8 | 0.0 |
| fees | completed | 7 | 0.0 |
| fundamental_shock | completed | 12 | 0.0 |

Variant definitions: double maker quantity; double noise probability (capped at 100%); add half an interval of public/private latency; add 10 bps to fees; add a 100-tick fundamental shock halfway through the run. Unchanged outcomes are retained. See sensitivity.json and each run's diagnostics.json for complete distributions, limitations and replay artifacts.
