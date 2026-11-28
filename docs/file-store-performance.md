# File-store performance repair — 2026-11-27

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

## Diagnosis

Both interrupted E1 attempts were writing to the same store. A profile of opening
that store and three health reads spent 19.0 seconds waiting for its exclusive
lock and 7.2 seconds loading state. Each operation read and verified the entire
journal, decoded and re-serialized the complete snapshot, and every write copied
all tables and rows. Compaction alone still left five reads taking 3.35 seconds.

## Changes

- Compare snapshot file bytes on every load; reuse decoded, checksum-verified data
  only when those bytes are unchanged. This is not a timestamp-only cache.
- Create transaction-local copies only for accessed rows; nested changes cannot
  mutate the cached snapshot. Publish only actual row changes.
- Compact automatically after 32 journal transactions, before a new write. Snapshot
  publication and journal reclamation retain the existing crash-safe ordering.
  A maintenance failure precedes the new commit, so retrying it remains safe.
- Materialize plain table dictionaries at the bundle-import validation boundary.
- Keep process locks, full journal verification, durable atomic replacement and
  fsync. No database migration or new dependency is required.

## Verification

On the same existing, compacted store, comparing committed pre-fix code with the
optimized backend in one process:

| Operation | Before | After |
|---|---:|---:|
| Five health reads | 3.8316 s | 0.1163 s |
| Three no-op write transactions | 6.7615 s | 0.0703 s |

These are storage microbenchmarks, not model latency or full-pilot speedups.
The full-window E1 run/replay test completed 50 decisions and 704 commits with
exact replay. Its suite passed 39 tests in 343.32 seconds. Additional consumer
coverage initially found four bundle-transfer failures; the boundary fix resolved
all four. Its focused rerun passed 17 tests, with one remote-backend test skipped.
Other file contracts, recording/replay and explorer checks passed. Remote-backend
acceptance was not rerun. Affected Ruff, mypy and whitespace checks passed.

New regression tests cover bounded automatic compaction, cross-instance visibility,
rollback of nested changes, altered-snapshot detection, warm-read cache reuse and
maintenance failure before a new commit. Existing tests cover journal damage,
failed commits, compaction interruption and separate-process idempotency.

## Live follow-up

The earlier experiments `5b2e80b4-ea51-4188-866a-48f6f99ecab9` and
`69d8d183-5f24-4c85-b1a4-24f464e03282` were stopped before changing runtime code.
Their partial runs are marked failed, with interruption notes and experiment
artifacts; immutable prior evidence remains available. They are not accepted runs.

Fresh experiment `8171347e-3059-443b-a4ad-e4d9db5b91b0` uses the repaired backend,
the same GPT-OSS 20B/Groq model, v2 prompt and existing spending limits. It is
finished with failed validation: clean-control exact replay passed, but a provider
error after 41 successful calls blocked the remaining arms. No pilot remains active.
See [subsequent error-handling improvements](model-errors.md).


## Stage timing and second bottleneck — 2026-11-27

The next live pilot's clean-control arm took 17m39s despite passing all 50 calls.
Further profiling identified `_mutation` scanning the whole operations table through
copy-on-write `.values()`: every candidate row was deep-copied. A profiled sample
spent 0.375s of 0.504s on this lookup. Profiling overhead is material: an unprofiled
same-store comparison measured 32.445ms and 3,376 copied rows before the fix versus
0.933ms and zero copied rows after it. The file backend now scans immutable row
references and copies only a matching row. Other backends retain their existing
lookup behavior. Existing idempotency, nested rollback and concurrency checks pass.

Execution now writes a separate `timing.json` artifact with total wall time,
provider wait, retry wait, storage API seconds/call counts by operation, and other
execution time. `simulation_seconds` is an inclusive stage subtotal, not another
additive component. Timing serialization itself follows the measured execution
boundary. Operational timings are outside deterministic result/commit evidence.
Replay reports its own total/storage/other breakdown in the validation manifest.
Its model dispatch remains disabled. Fresh timing tests confirm partition totals,
failed-operation accounting, artifact persistence and exact replay.

The preceding pilot was stopped before source changes; its passing clean-control
arm and partial campaign evidence remain stored, with an interruption artifact.
Experiment `85cd97cc-aa49-42cf-af22-6a636d1af5cf` is the new timed pilot. Stage
measurements and full live acceptance are pending its completion. A proposed
five-interval diagnostic was rejected by E1's fixture contract before any dispatch;
the full pilot is used instead.


### Live-sampled dominant scan and final projection fix

A 20-second py-spy sample of the first timed pilot recorded 19.16 seconds of
active-thread samples. Storage calls occupied about 18.84 seconds; copy-on-write
row access occupied 12.8 seconds, predominantly event scans in `commit_transition`.
These are sampled active-thread inclusive timings, not additive wall-clock stages.
The full stage artifacts provide the non-overlapping wall-clock breakdown.

Every commit scanned prior events and deep-copied complete payloads merely to
compute maximum sequence and event time/phase. On the accumulated store, an
unprofiled comparison returned the same event position in 1.209651 seconds with
4,837 copied rows versus 0.007330 seconds with zero copies after the fix. The file
backend now projects only sequence/time/phase without copying payloads. Commit
boundary lookup similarly copies only its matching row. PostgreSQL behavior is
unchanged. The smaller idempotency lookup fix alone was insufficient.

Regression verification passed 46 tests in 51.33 seconds, including file durability,
rollback, process concurrency, event-position projection, stage timing, lifecycle
and exact replay. Affected lint/type and whitespace checks passed.

The first timed attempt was retained as incomplete before applying this measured
fix. Experiment `719e3c61-b92c-4fe9-a2da-383257cb17c8` is the new full timed pilot
with the same model, retry policy and spending limits. Its first complete stage
breakdown and full acceptance are pending.


### Snapshot serialization and verified-cache reuse

A subsequent 20-second idle-inclusive main-thread sample attributed 16.04 seconds
to storage, 1.94 seconds to model wait/parsing and 2.00 seconds to other work.
After eliminating event payload copying, snapshot JSON became the dominant cost.
Compaction serialized the same body twice, then the next transaction decoded and
verified the snapshot this process had just published. Publication now serializes
once and retains the exact successfully published bytes and owned table mappings.
Every load still reads and compares snapshot bytes; externally changed snapshots
still undergo checksum verification. Durable replacement and journal checks remain.

Verification: 47 targeted tests passed in 49.87 seconds; affected Ruff and mypy
checks passed. The interrupted projection-only pilot is retained as incomplete.
The fresh timed pilot is f58fef69-a4f8-4d75-9ccd-d4d129fc9792, using the same
GPT-OSS-20B/Groq configuration and budget. Full execution and replay stage totals
remain pending; sampling measurements above are not full-run totals.
