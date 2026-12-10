# Critical analysis and archival publication

Implemented in seven phases on main, 2026-12-09. Existing model-rate changes are
preserved. Initial phase validation used disposable stores and recorded/fake
model responses. Subsequent Z440 deployment, production-sized benchmarks and
scale-test fixes are documented in [production validation](critical-analysis-production-validation.md).

Ownership: the framework supplies storage-neutral contracts, integrity/access
checks, publication, indexing, queries, jobs and rendering. Packs supply domain
meaning, measurements, projections and presentation. Experiment configuration
selects policies and scenario settings; it does not implement persistence.

## Work and verification ledger

1. Contracts and coverage: implemented. Full immutable retention is mandatory;
   critical versus full materialization is independently selected. Two sweeps:
   contract/integrity; configuration/isolation and cross-pack compatibility.
   Sweep 1: three contract tests passed (missingness, finite values, privacy,
   publication boundary and retention validation). Sweep 2: four tests passed,
   including market/cooperative hook compatibility and operational policy
   configuration. Import sorting issues found by Ruff were corrected.
2. Publication and archive transfer: implemented. Sweep 1 checked verification,
   immutable identities, retries and partial failures. Sweep 2 checked concurrent
   Ray imports, packing and recovery. Fixed persisted-row registration, ready-state
   ordering and retry downgrades. Initial regression gate: 26 passed, 4 skipped;
   remote coverage subsequently passed in the final gate.
3. Database metric samples and charts: implemented. Sweep 1 checked exact values,
   versions, extrema and missingness. Sweep 2 checked SQL/file equivalence,
   reduction, source boundaries and artifact-free chart reads. Fixed PostgreSQL
   final-metric foreign keys using verified commit boundaries. Both-store tests pass.
4. Agent/model/tool analysis: implemented. Sweep 1 checked exact prompts, history,
   results and attempt/turn identity. Sweep 2 checked access, keyset pages, lazy
   content and actor filters. Fixed tool/turn actor attribution from payloads.
5. Communications and shared content: implemented. Sweep 1 checked publications,
   projections, recipients and provenance. Sweep 2 checked scoped deduplication,
   access isolation and separation of advertised claims from transformations.
   Fixed recipient extraction to use configured readers; empty-reader spaces
   create no recipient rows. Content/projection regression tests pass.
6. Pack projections and UI migration: implemented. Sweep 1 reconciled market,
   cooperative and toy projections and external-pack boundaries. Sweep 2 checked
   desktop/mobile rendering, charts, lazy details and legacy paths. Fixed missing
   summary coverage, accessible labels, chart callback and offscreen details.
7. Archive jobs and rollout: implemented. Sweep 1 checked expired leases, failed
   job retry, idempotent reconstruction and deletion races. Sweep 2 checked
   archive-to-replay end-to-end, backfill, migrations and concurrent imports.
   Exact replay passes across three packs; deletion cannot recreate a removed
   run. Materialization now preserves the original error after concurrent deletion.

## Additional final sweeps

1. Architecture/evidence integrity: checked imports and backend interfaces,
   portable references, metric boundaries, immutable content, deleted-run fencing
   and reconstruction. Replaced service access to backend configuration with
   storage interface methods. The external-pack/boundary gate passed 43 tests;
   its architecture failure was repaired and that check subsequently passed.
   Final Ruff and mypy pass (209 source files).
2. Integrated performance/UI: the PostgreSQL/MinIO and Ray gate passed **71 tests
   in 246.98 seconds**, including two performance sweeps. Its harness also passed
   13 migration tests. Browser end-to-end passed **1 test in 15.17 seconds** with
   no JavaScript errors, covering charts, spaces, exact prompts, mobile layout
   and background materialization. Screenshots were visually inspected.
   Frontend type checks, 34 tests and production build passed.

Final targeted regression: **16 tests passed in 40.81 seconds**, covering actor
attribution, content, deletion during materialization, three-pack replay/backfill
and architecture. Gate counts overlap and should not be added together.

Commands used for final gates (repository virtualenv):

```text
python -m tests.run_services --config data/services.yaml tests/test_critical_remote.py tests/test_analysis_storage.py tests/test_analysis_metrics.py tests/test_analysis_content.py tests/test_analysis_archive.py tests/test_ray_execution.py tests/test_critical_performance.py -q
python -m pytest tests/test_analysis_archive.py tests/test_analysis_projection.py tests/test_analysis_content.py tests/test_critical_end_to_end.py tests/test_architecture.py -q
python -m pytest tests/test_critical_browser.py -q
python -m mypy
```

## Measured performance

Synthetic workload: 20,000 metric samples, five selected ranges, two sequential
sweeps, at most 200 returned points per query. These are local measurements,
not a production SLA or a measured speedup over the old importer.

| Backend | Publish 20,000 samples | Sweep 1 query range | Sweep 2 query range |
| --- | ---: | ---: | ---: |
| PostgreSQL/MinIO | 2.40 s | 48–386 ms | 45–294 ms |
| File | 1.41 s | 94–162 ms | 107–141 ms |

Tests verify returned point bounds and original counts. End-to-end tests fail
if chart requests fetch artifacts. Critical publication tests verify that raw
commits/events are absent until materialization. Evidence is under
`data/validation/critical-performance-*.json` and `data/validation/critical-ui/`.

## Rollout and limits

Apply migration `0010_critical_analysis` before deploying to PostgreSQL. New
remote runs default to critical materialization with full archive retention.
Existing runs remain readable; backfill is explicit. Legacy branches and packs
with engine-only custom projections require a pack-specific backfill. Critical
charts use simulation time when round boundaries are unavailable. Individual
details must fit the configured content-pack limit; oversized details fail
publication explicitly rather than being truncated. Bundle verification still
loads portable contents in memory; streaming multi-gigabyte imports remain
separate work. Production-sized import measurements are in the report above.

## Recovery prerequisite

Z440 recovery completed: all 23 preserved completed runs passed destination
status and canonical commit-boundary verification. Six incomplete worker
recordings remain retained. Evidence: data/import-audit-ed551505 on Z440.

## Integration baseline

Concurrent commit 9db68d1 already implements pre-upload packing and bounded
parallel Ray imports. Phase 2 builds on those changes rather than replacing
them. Their existing integrity/retry and scheduling tests remain required.
