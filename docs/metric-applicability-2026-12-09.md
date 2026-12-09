# Applicable metric tiles

The market pack now selects summary metric keys from each recorded run's
configuration: basic trading, private-value welfare, portfolio allocation, or
customer demand. Other packs retain all declared metrics unless they implement
the optional `applicable_metrics(config)` hook. Empty selections are supported.
The browser remains scenario-independent. Run summaries, experiment comparisons,
hierarchy headlines and All runs discovery use the same applicability selection.

Applicable metrics remain visible when their measurements are missing. Reasons
distinguish incomplete runs, pending ingestion, absent/duplicate records,
missing/incompatible definitions, scope/parameter/horizon mismatches, explicit
recorded missingness, and invalid numeric values. Valid zero and negative values
are preserved. No measurements or stored artifacts are rewritten.

Two review sweeps covered:

1. Applicability, mixed run configurations, fallback for other packs, numeric
   boundaries, recorded reasons, and definition compatibility.
2. API/storage integration, discovery and hierarchy consistency, browser summary
   tiles for all market modes, existing charts, and narrow-screen overflow.

The second sweep found discovery's separate headline construction still using
all declared metrics; it now applies the same pack hook. Browser fixtures were
corrected to log in before creating extra runs, target the summary container,
and execute model runs outside Playwright's event loop.

Validation completed: 58 first-sweep checks; 48 passing second-sweep regressions;
22 summary API checks across both backends; and a final 36-check unit/browser
pass plus both corrected legacy-chart cases. The final browser coverage includes
all three configured market modes and the basic market on file and PostgreSQL/
MinIO storage. Lint, type checking for the five changed service/pack files, and
staged diff checks passed. No frontend code or database migration is required.
