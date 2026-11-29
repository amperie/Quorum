# 2026-11-29 acceptance

Scope: today's market pricing, private-value efficiency, information-space feeds,
pack-owned presentation, shared filters and tabs, agent metadata, and the
10-agent / 100-round example. All changes remain on `main`.

## Bug sweep 1: data and recording

- Fixed equal-timestamp market snapshots selecting the older arrival.
- Fixed delayed value signals replacing newer observations.
- Checked private-value capacity, surplus calculations, seeded quote variation,
  feed isolation, artifacts, durable metadata and exact replay.
- Added a regression combining same-time public updates and delayed signals.

## Bug sweep 2: UI and presentation

- Fixed an invalid range submitted during an outstanding filter request leaving
  the views permanently inert; a browser regression reproduces the sequence.
- Capped chart-click windows at the run horizon and repaired zoom-out from a
  manually selected window beyond the run.
- Fixed compact agent observations failing to unwrap information-space records
  and preferring stale account snapshots. Added projection regression coverage.
- Checked shared filters, event-count bubbles, tab persistence, outcome detail,
  chart scope, mobile overflow, agent search/config dialogs, safe text rendering,
  keyboard dismissal and focus restoration.
- Extended the full-size acceptance test with agent descriptions and profile
  inspection; updated its navigation and pack-defined dimension assertions.

The framework consumes generic presentation fields; market labels, outcome
selection, featured series and attention thresholds remain pack-owned. Charts
inherit the time range, while recorded aggregate series retain their declared
scope rather than implying participant/category-specific recomputation.

## Verification

Tests use local models or scripted agents, disposable storage, HTTP and Chromium;
they do not call paid model providers or mutate existing user runs.

The full-size test verifies 10 described agents, 100 decisions, 80 executions
totaling 160 shares across three instruments, filtered HTTP activity, desktop and
390px browser layouts, and the final replay hash. The metadata test separately
checks resolved configuration, both manifests, freshly constructed API services,
empty activity windows, and replay on file and PostgreSQL/MinIO storage.

- Broad file-backend regression: 938 passed, 24 service-dependent skips,
  36 remote variants deselected, and 20 subtests passed. Its two failures were
  outdated browser assertions for controls moved into tabs/shared filters.
  The final full-size test subsequently passed in 1,172.15 seconds, and all nine
  time/volume display tests passed after using the shared range event.
- Final focused market checks: 17 passed after separating the small efficiency
  regression fixture from the concurrently expanded 100-round example.
- Ruff and mypy passed (118 source files); changed text files decode as UTF-8,
  and patch whitespace checks passed.
- The initial CLI replay failure was a source-fingerprint mismatch while fixes
  were still being edited. Final CLI acceptance runs with source held fixed.

- Final service-backed browser, API, recording and CLI acceptance: **209 passed**
  in 1,991.04 seconds, with **13 migration checks passed**. This includes both
  file and PostgreSQL/MinIO variants, metadata durability, filter races, market
  efficiency charts/artifacts, backend lifecycle/cutover and exact replay.
  Disposable PostgreSQL and MinIO containers were removed after completion.
- Concurrent expanded efficiency example: full CLI run, ten agent profiles,
  ledger checks and both 100-point API series passed (60 trades; 64.2178%
  efficiency). Its optional full-size replay was stopped and remains unverified;
  the small efficiency fixture's exact replay passed on both storage backends.
  The original `market_scale_10x100.yaml` full-size replay passed separately.
  See `market-allocative-efficiency.md` for measured file-store costs and the
  disposable-store compaction used before querying the expanded example.

Local JUnit records: `data/today-sweep1.xml`,
`data/today-final-full-run.xml`, `data/today-final-volume2.xml`,
`data/today-final-market.xml`, and `data/today-final-services.xml`.
