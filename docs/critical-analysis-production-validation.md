# Z440 deployment and production-sized import validation

Date: 2026-12-09 (America/Los_Angeles).

## Deployment

The implementation was pushed to main (`899529e`) and pulled on Z440. The user
ran the deployment workflow; migration `0010_critical_analysis` is recorded as
applied, runtime grants were refreshed, and quorum.service restarted successfully.
The deployment configuration intentionally points to `data/runtime.env`, which
excludes migration credentials. Use `bash setup.sh --migrate-only` for deployment;
its migration connection reads the repository `.env`.

Production-scale validation found and fixed four issues:

- `fe3b9f4`: backfill now reads one consistent snapshot and requests compact
  commit headers instead of expanding journal payloads to find model bindings.
- `acdad38`: critical decision details retain proposed actions and emitted
  events, while repeated observation snapshots stay in the archive. One observed
  late-round decision contained 41,586,319 bytes of observation views versus
  4,073 bytes for actor order, actions and emitted events. Exact LLM inputs remain
  separately retained. This fixes a real critical/archive separation error.
- `2f5d24e`: ordinary charts no longer wait for agent-state-history snapshots.
  State charts load explicitly. Legacy round axes read compact event metadata.
- `16be962`: bundle export reuses a read snapshot across artifact reads instead
  of reopening the file catalog for each object. Source revision checks still
  run before and after the snapshot. Nineteen archive/export tests and a focused
  snapshot-reuse regression passed; two remote variants were skipped locally.

Post-fix checks: nine projection/replay/architecture tests; twelve inspection
checks (ten additional remote variants skipped in that local gate); browser
end-to-end including an assertion that metric charts do not fetch state history;
34 frontend tests, frontend type/lint checks and production build; Ruff and
mypy (209 source files). Earlier remote integration coverage is recorded in the
[phase ledger](analysis-publication-progress.md).

## Workload and isolation

The benchmark uses the original completed run
`a64b74ca-035d-5687-8aa1-e5d263c10c7a`, preserved in
`data/import-audit-ed551505` on Z440. Its earlier recovery import took 471.91 s,
including 60.53 s validation, 365.73 s import and 45.35 s compaction. That is a
historical comparison, not a controlled before/after measurement.

A local copy is backfilled without provider calls, then exported with its
critical projection. The final corrected backfill took 263.81 s; this one-time
legacy preparation is excluded from new-run import timings. Original completed
runs and their retained bundles are unchanged.

Two sequential sweeps compare critical and full materialization in fresh
`benchmark_*` schemas in the same PostgreSQL database and separate `benchmark/`
prefixes on the same MinIO service. Neither sweep measures an idempotent retry.
The benchmark checks final commit hashes, completion state, journal presence,
indexed row counts and all declared metric chart queries. Source and target
schemas must be explicitly isolated; the command rejects ordinary production
schema/prefix names and nonempty targets.

```bash
python scripts/benchmark_archive_import.py retained.zip --prepare --output data/benchmark/source
python scripts/benchmark_archive_import.py data/benchmark/source/projected.zip \
  --config data/benchmark/critical.yaml --output data/benchmark/critical
python scripts/benchmark_archive_import.py data/benchmark/source/projected.zip \
  --config data/benchmark/full.yaml --output data/benchmark/full --full
```

## Existing-run compatibility

After migration, all 23 completed runs remained discoverable and their run
metadata endpoints succeeded. Representative DeepSeek, Qwen, Nova, deterministic
and GPT-OSS efficiency charts each returned all 100 recorded measurements.
Before the additional legacy-chart fixes, combined cold descriptor/series reads
took 22–106 s. These old runs have not been silently backfilled; their original
full-history path remains supported.
Repeating the same metadata/descriptor/efficiency-series checks through a fresh
viewer running the fixed code took 1.64–1.94 s per representative run. This is
an observed application check, not a cache-controlled latency guarantee.

## Import measurements

Projected portable bundle: 103,809,114 compressed bytes; 721,738,486 expanded
bytes. It retains 10,809 commits, 29,221 raw events, 82,458 shared payload nodes
and 1,000 model calls. Critical publication creates 19,767 metric samples,
55,939 analysis rows and 15,121 scoped exact-content references; raw journal
tables stay empty until materialization. Corrected export took 141.46 s.

| Mode | Sweep 1 | Sweep 2 | Database tables + indexes | Ready object bytes |
| --- | ---: | ---: | ---: | ---: |
| Critical | 98.21 s | 98.68 s | 137,052,160 | 104,359,005 |
| Full | 406.90 s | 391.46 s | 464,764,928 | 176,259,846 |

Across both sweeps, critical publication averages 98.44 s versus 399.18 s for
full materialization: **4.05 times faster**, with
70.5% less database space. Both modes retain the complete archive; full mode
also materializes the original evidence. This is one representative large run,
not a workload-wide throughput claim. Sweeps run sequentially against fresh
schemas/prefixes; caches are not artificially flushed.

Each finished import checks all 140 declared chart series, with a 200-point
response budget. Critical-query maxima were 34.3 ms and 32.3 ms. Full sweep 1's
maximum was 119 ms; full sweep 2's maximum was 486 ms. All 560 returned series
were available and within the budget.
The original final commit hash is unchanged in both modes.

Browser verification passed for five representative runs (DeepSeek, Qwen,
Nova, deterministic, GPT-OSS), with all 100 efficiency points rendered and no
JavaScript errors. Screenshots were visually inspected. This final check used
a temporary loopback-only viewer running the latest code against the actual
production database, with background workers disabled. The temporary viewer
was stopped after validation.

The main service remains healthy but still needs `sudo systemctl restart quorum`
to load the final Python performance fixes. Its migration/startup was verified
after the initial deployment; SSH lacks sudo authentication for the final
restart. No additional migration is required. Original runs were not modified,
and isolated benchmark schemas/prefixes remain available for audit.
Raw evidence is kept under `data/critical-benchmark/` on Z440 and
`data/validation/z440-deployment/` and `data/validation/z440-latest/` in the local
workspace.
