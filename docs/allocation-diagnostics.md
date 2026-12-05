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
