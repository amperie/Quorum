# Cooperative analysis and performance audit — 2026-12-05

## Changes

- Pack-owned categories, selection reasons, independent evaluations, round and
  participant filters, candidate report filters, and readable microsecond times.
- Generic timeline progress map: bounded event clusters, hover/focus callouts,
  connectors, keyboard inspection, and local scrolling on narrow screens.
- Exact simulated solve/finish times, last evaluated violation count, best verified
  makespan; missing values remain missing. Critic ratings do not establish success.
- Cooperative decision ticks stop after termination; queued evidence still drains.
- Timeline events and bounded progress samples share one snapshot/read request.
  Partial commit selections explicitly omit progress instead of exposing later data.
  Compact projection tests forbid raw event reads for the main analysis queries.

## Sweeps

Correctness sweep: exact evaluation versus finish timing; nonzero starts; unsolved
metrics; authenticated event summaries; no fabricated pre-evaluation progress;
candidate identity, selection reasons and critic scope. Fixed optional-plugin
compatibility in presentation version handling.

Integration/usability sweep: filtered ranges and commit boundaries, dense marker
grouping and large integer timestamps, focus/click evidence inspection, mobile
overflow, source-versus-delivery semantics, terminal delivery draining, exact replay
and ingestion equality. Fixed overlapping timeline labels and a stale browser test
that assumed incompatible experiment runs must occupy one plot.

## Serial local measurements

Evidence is under `data/cooperative-audit/`. These are single-machine observations,
not statistical performance guarantees. The same deterministic revision task was
used before and after; the long case extends only the planned horizon.

| Measurement | Before | After |
| --- | ---: | ---: |
| 300 µs horizon: execution + persistence | 5.33 s | 5.18 s |
| 3000 µs horizon: execution + persistence | 17.16 s | 4.96 s |
| Short run commits | 91 | 73 |
| Long run commits | 361 | 73 |
| Short recording ingestion | 0.572 s | 0.432 s |
| Long recording ingestion | 1.781 s | 0.541 s |

Ingestion profiling verifies commits, events, models and artifact bytes. Most of
the long-case gain comes from eliminating post-terminal decision work. Short-case
execution is effectively flat; additional meaningful metric/event records have a
cost. These results do not establish optimal throughput for large experiments.

The first progress implementation opened the timeline in 0.497 s versus 0.155 s
without progress. The final version combines its event and progress requests;
final browser timing and screenshots are in `ui-final/`: timeline open **0.214 s**,
run overview open **1.360 s**, no browser errors. The added progress UI therefore
costs about 59 ms relative to the original timeline in this local observation.

## Validation

The broad regression gate initially passed 465 tests and found five optional-plugin
summary failures; the corrected presentation/timeline/browser gate passes all 38
tests (`final-targeted.xml`). The broad gate includes all 20 deterministic baseline
runs and exact replays. Frontend: 17 source tests, TypeScript, ESLint and production
build pass. Affected Ruff checks and strict mypy for 12 production files pass.

The first real PostgreSQL/MinIO gate passed 13 migration tests and 12 integration
tests, with one outdated workspace chart-count assertion subsequently corrected.
The cooperative remote test exercises execution, exact replay, compact analysis
queries and the actual browser. The final remote gate passes **9/9 integration
tests plus 13 migration tests** (`remote-final.xml`). The final production-bundle
browser pass also verifies cluster selection, keyboard inspection, timeline mobile
overflow, charts, and absence of a separate progress-series request. Screenshots
were visually inspected; final UI evidence is in `ui-final/`.

## Additional pre-push sweeps

Two further reviews covered keyboard lifecycle and sparse/dense progress rendering,
then protocol boundaries, bounded reads, market interval semantics and regression
integration. Fixed focus loss after changing a clustered event, cleared the
connector on Escape (including Escape from the callout), and rendered individual
progress samples so a one-sample window is visible. Cluster sizes are now printed
beside their markers. Browser assertions cover focus retention and dismissal.

The pre-push gate uses `push-regressions.xml` and `push-remote.xml`. Performance
passes are serial, after those jobs, with fresh ingestion destinations and separate
browser sessions; outputs use `push-ingestion-*` and `push-ui-*`. Existing market
diagnostics edits are included in the reviewed source and rebuilt UI bundle.

Final results: **478 local regression tests**, **15 real-backend integration tests**,
**13 migration tests**, and **17 frontend tests** pass. Ruff, strict mypy for the
12 affected engine/pack files, TypeScript, ESLint, production build and diff checks
pass. Both final browser sessions pass with no browser errors; screenshots were
visually checked.

| Serial pass | Ingestion | Timeline open | Category filter | Run overview |
| --- | ---: | ---: | ---: | ---: |
| 1, short recording | 0.351 s | 0.224 s | 0.909 s | 1.366 s |
| 2, long recording | 0.481 s | 0.273 s | 0.946 s | 0.896 s |

Both browser sessions use the short recording. Both ingestion passes verify all
commits, events, model records and artifact bytes. Category changes refresh shared
analysis state and remain noticeably slower than opening the timeline; these
measurements establish sub-second filtering locally, not instantaneous interaction
or a large-run latency guarantee.
