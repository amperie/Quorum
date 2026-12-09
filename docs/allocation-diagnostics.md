# Allocation heatmap

Run diagnostics use at most ten equal simulated-time intervals per stock, rather
than one box per change in private values. Each box reports cumulative realized
gains divided by cumulative available gains at its end. These boxes are not
additive. Value changes open new accounting periods and contribute no trading
gains themselves. Headline totals and experiment comparisons still use the
original valuation-period accounting.

Interior intervals are start-inclusive and end-exclusive. The final interval
includes all recorded fills at the run boundary. Selecting a box loads its
end-of-interval holdings and filters evidence to that interval. Narrow screens
scroll the heatmap horizontally.

Version 2 diagnostic artifacts include both valuation cells and time cells.
Existing version 1 artifacts remain readable, with a legacy-view notice. After
deploying the code, rebuild a finalized root run's derived diagnostics with:

```sh
.venv/bin/python -m quorum.services.backfill_diagnostics data/deployment.yaml RUN_ID
```

This does not call models, rerun the simulation, or replace original results.
It publishes version 2 artifacts alongside version 1. Refresh the run afterward.

## Per-agent charts

Open a run → **Charts** → **Show recorded charts**. Under **Agent comparisons**,
choose an **All agents** metric. Each agent has a stable color and a checkbox;
**Show all agents** and **Hide all agents** control visibility. The run's shared
time window applies. Select a point to inspect its exact recorded value.

The market pack supplies cumulative economic gain, losses from harmful trades,
executions, accepted new orders, rejected actions, model attempts, failed model
attempts, failed agent turns and allocation gap. Existing information-age,
executed-quantity and open-order series are also grouped when recorded.

Economic gain includes execution cash flows and inventory utility at the
preferences in effect for that execution. Preference changes earn no gain by
themselves. Harmful-trade losses accumulate as positive amounts without offsetting
profits. Allocation gap sums absolute share differences from one optimal
allocation across stocks, at up to ten interval ends. It is not an individual
efficiency percentage, and ties can admit other optimal allocations. Model
attempts include retries and intermediate calls; failed turns are distinct.

New portfolio recordings publish `market.agent-series.v1.<actor>.json` artifacts.
Existing finalized root runs can acquire them using the same backfill command
above, including runs that already have version 2 diagnostics. Original results
are preserved and no LLM calls are made. Without those artifacts, new economic
series show an unavailable message; existing recorded activity series still work.
