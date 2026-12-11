# Legacy versus critical import on Z440

Measured December 10, 2026, using code at `b4b654b`.

## Results

| Measurement | Legacy import | Critical import |
| --- | ---: | ---: |
| Sweep 1 | 253.32 s | 99.03 s |
| Sweep 2 | 258.53 s | 99.14 s |
| Mean import time | 255.92 s | 99.09 s |
| Database tables + indexes (mean) | 329.27 MB | 137.03 MB |
| Ready object storage | 60.26 MB | 104.36 MB |
| Combined target storage | 389.53 MB | 241.39 MB |
| Chart descriptor discovery (mean) | 1,182 ms | 46 ms |
| Efficiency chart query (six-read mean) | 120.2 ms | 22.1 ms |

Critical import is **2.58 times faster**, using 61.3% less import time,
58.4% less database space and 38.0% less combined target storage. Object storage
increases because the complete portable archive is retained there. MB means
decimal megabytes. These are two measurements of one representative large run,
not a statistical throughput guarantee.

All four imports completed without errors, preserved the original final commit
hash and returned exactly identical 100-point efficiency charts. Critical
publication reports `critical=available`, `archive=verified`, `history=archived`.
It creates 19,767 metric samples, 55,939 analysis records and 15,121 content
references; journal tables remain empty. Legacy import materializes all 10,809
commits, 29,221 events and 1,000 model calls.

The earlier 4.05-times result compared critical import with **critical publication
plus full materialization**, which performs more work than the legacy import
alone. The 2.58-times result is the direct comparison requested here.

## Method

Two sequential sweeps import the same completed 100-round market run into fresh,
isolated PostgreSQL schemas and MinIO prefixes. The first sweep runs legacy then
critical; the second reverses that order. Caches are not flushed. Production runs
are untouched and no model calls are made.

The legacy method calls the retained `import_bundle` API on the original
94,716,186-byte bundle. The critical method calls `publish_bundle` with
`materialize=False` on its 103,809,114-byte projected counterpart. Both contain
the same original simulation history: 10,809 commits, 29,221 events and 1,000
model calls. This compares the two import methods in current code, not two
historical application versions. Unlike the previous full-materialization
benchmark, the legacy arm does not also publish indexed critical data.

Timings include bundle validation and storage publication, excluding database
schema setup, chart checks and legacy projection preparation. The previously
measured one-time backfill (263.81 seconds) and export (141.46 seconds) are
additional costs when converting an old run. This benchmark does not measure
the total simulation/export/import pipeline or concurrent import throughput.

Database sizes include tables and indexes. Object sizes count ready objects in
each isolated target; they exclude original source bundles, backups and WAL.
Chart checks use `market.allocative_efficiency_percent`, request up to 200 points
and expect all 100 recorded points. Three consecutive reads follow descriptor
discovery, so these are warm application-service timings, not browser latency.

## Evidence

Z440 retains the driver at `data/benchmark-legacy-critical.py` and results under
`data/legacy-critical-20261210/`, with progress in
`data/legacy-critical-20261210.log`. Isolated schemas and object prefixes remain
available for inspection. The local evidence copy is under
`data/validation/legacy-critical-20261210/`.
