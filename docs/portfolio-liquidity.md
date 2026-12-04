# Portfolio fixes and bounded liquidity experiment

The portfolio prompt now removes irrelevant private-schedule instructions and fields,
expresses automatic quote expiry in rounds as well as microseconds, and distinguishes
current-holding marginal values from values conditional on all outstanding buys filling.
Arithmetic assistance exposes both schedules; unfilled orders are not treated as holdings.
Portfolio prompts use version `market-portfolio-v2`.

`scenario_params.exchange.reject_outside_collar` optionally rejects submission and
replacement prices outside the tick-aligned execution collar (`price_outside_collar`).
It defaults to false for existing scenarios and is enabled in the new comparison.
The execution collar remains active. Rejected replacements leave existing orders intact.
This intentionally also rejects aggressive limits outside the collar that might otherwise
execute at a safe resting price. It is an admission rule, not a change to fill prices.

## Matched market-maker arms

`configs/market/market_portfolio_liquidity_comparison.yaml` defines three paired seeds,
100 rounds, ten LLM traders and an eleventh funded dealer. It has two conditions:

- `inactive_dealer`: the dealer holds its endowment and submits no orders.
- `bounded_market_maker`: the same dealer quotes both sides of each stock.

Both conditions use fixed values, arithmetic assistance, five-round expiry, identical
cash/endowments and 40 issued shares per stock. One share per stock is transferred from
each of traders 1–4 to the dealer in BOTH conditions. These conditions are comparable
to each other, not directly to the previous ten-trader endowment or flip experiment.

Dealer parameters:

- Initial inventory and target: four shares per stock; hard portfolio capacity: eight.
- Initial cash: 120,000 minor units ($1,200); no borrowing, shorting, or replenishment.
- Quote size: at most three shares per side per stock, reduced by available resources.
- Half-spread: ten ticks; initial quotes $99.90/$100.10 (20 basis points full spread).
- Quote center: last public transaction price, skewed two ticks per share away from target.
- Inputs: its own delivered account snapshot and public quotes/prices; no other private values.

The dealer can submit up to six quote actions per round. The engine proposal ceiling
is six in both arms; each LLM still emits one action. Quotes refresh at decision boundaries,
not after every fill. No quote is guaranteed when cash, inventory or the price band binds.
The policy avoids crossing its own existing opposite quote and withdraws out-of-band sides;
the effective spread can consequently widen. The cash budget is shared across all stocks.

Dealer holdings have an explicit constant marginal valuation of 10,000 minor units.
They remain in the allocation optimizer and realized welfare in BOTH arms, including the
inactive dealer's inventory. This is a declared valuation convention, not a claim that a
middleman has intrinsic consumption utility. Ending inventory is retained, never forced
flat or discarded. `portfolio_allocation.json` includes initial/current cash and holdings
for every account, alongside values and the terminal allocation measurement.
The optimizer can move the inactive dealer's holdings too, so it remains an upper bound,
not an executable strategy. This treatment tests supplied liquidity and extra dealer action
capacity together; it does not isolate model intelligence or guarantee higher efficiency.

## Operational timing

`timing.json` retains total, simulation, model-wall, retry and storage timings, and adds:

- `rate_limit_wait_seconds`: summed local pacing waits across attempts.
- `provider_request_seconds`: summed adapter time excluding local pacing waits.
- `simulation_recording_seconds`: storage time inside the simulation.
- `simulation_compute_seconds`: simulation wall time minus model, retry and storage time.
- `finalization_seconds`: final artifact construction, sealing, ingestion and publication.

Attempt durations are sampled at gateway return, including failures and timeouts. Concurrent
attempt durations overlap; do not add their totals to model wall time. Replay records and
hashes do not include operational measurements. Ray worker results additionally include
`worker_timing.bundle_export_seconds`, also retained in `worker-timing.json` beside the
exported bundle. That post-export duration cannot be inside the bundle it measures.

No paid experiment is launched by this change. A full-horizon performance gate remains
necessary before claiming that the historical timeouts are resolved.

## Validation record

Sweep 1 checked prompt units and cleanup, conditional values, rejection atomicity,
identical starting economics, finite cash across stocks, inventory caps, empty-resource
behavior, dealer trades and deterministic replay. Sweep 2 checked band-edge withdrawal,
timing under provider failures/concurrency, and cancelled-worker export/recovery.

The broad market/core-model/timing/Ray run passed 428 checks; its final cluster check
initially failed when source changed during concurrent work. Three remaining worker
checks passed separately, and the existing-cluster test passed with stable source and
an explicit ephemeral authentication token shared by the test head/client: 432 passing
regression checks in total. No production authentication or provenance check was relaxed.
The 100-round hold-only preprocessing test passed in the earlier interrupted run and was
excluded from the broad rerun; it is not a trading-heavy performance benchmark.
Additional focused timing/retry/concurrency and maker edge checks passed. Ruff and mypy
passed for this change; later optional bargaining/replication work in the coordinated
experiment chat requires its own final combined checks.
