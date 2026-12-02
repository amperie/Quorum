# Run workflow performance implementation

Branch: `performance/run-workflow`. Baseline: `5bcfbf5`. The user authorized a new
branch on December 1, 2026. No CI changes; existing scientific evidence is untouched.
Other work in this shared checkout includes the agent inventory UI.

## Phases and validation

1. **Baseline.** Read-only `tests.profile_reads` measured an existing run in the
   174 MB default file store. `tests.profile_workflow` measured 10 scripted rounds
   in a fresh store and verified exact replay. Sweep one checked workload and
   no-provider assumptions; sweep two checked existing-store/output safeguards and
   corrected response sizes to UTF-8 bytes.
2. **UI read models.** Request-scoped read sessions share one verified file snapshot
   or PostgreSQL transaction. New recordings carry a bounded, versioned compact
   explorer artifact; old/branched runs retain the raw fallback. Presentation and
   boundary signatures prevent stale projections. Caches use byte budgets rather
   than a 10,000-point/event cutoff. Sweep one fixed legacy fixtures and projection
   scan-limit checks (35 tests passed). Sweep two fixed presentation invalidation
   and optional projection finalization; 10 follow-up tests passed, five remote
   variants were subsequently covered by the real-service gate.
3. **Storage.** PostgreSQL uses a bounded psycopg pool; session blob locks remain
   separately owned to avoid nested pool exhaustion. Evidence pages issue seek
   cursors while accepting old offset cursors. Raw JSONL compression/publication
   uses bounded chunks and verifies the stored compressed bytes before atomic
   catalog publication. File evidence uses revision-scoped run indexes; snapshot
   bytes/checksums are still verified. Sweep one: 30 file/failure tests passed.
   Sweep two: 49 real PostgreSQL/MinIO and file checks plus 13 migration tests
   passed. Additional file-index tests caught owner-based artifact indexing and
   an inherited method-name collision; both were corrected. Bounded raw-stream
   and projection/read tests passed after those corrections.
4. **Engine lookups.** Bounded identity caches index immutable delivery records,
   information-space sources/projections and topology. Scheduler snapshots reuse
   sorted pending entries until queue mutation. These indexes are derived, absent
   from canonical records, and do not change trace ordering. Sweep one: 68 focused
   tests passed. Sweep two: 87 engine/recording/extension tests passed (one remote
   case awaits the final service gate). Custom scheduler isolation remains intact.
5. **State identity.** `engine.state_identity: merkle-v1` selects a domain-separated
   structural digest with bounded weak caches for immutable records. The existing
   `canonical-v1` mode remains the default when absent. The 10-agent/100-round
   allocative-efficiency example explicitly selects the new mode. Canonical initial
   state and artifact checks remain unchanged; checkpoints match their committed
   boundary identity, including the canonical initial boundary. Sweep one: 43 tests
   passed. Sweep two: 19 backend replay/checkpoint tests and mypy passed. A fresh
   10-round market execution with Merkle identity passed exact replay.
6. **Final acceptance.** Completed. The UI sweep found serial featured-chart
   loads followed by redundant range fetches, repeated requests on visibility
   toggles, unbatched timeline reads and double response serialization. These are
   fixed. The cross-change gate passed 112 tests; the browser gate initially
   passed 13 with one obsolete same-pinned-range test assumption, then the
   corrected test passed. The migration parser was updated to accept pool
   settings: 88 configuration/browser checks and 20 subtests passed. Seven
   additional concurrency/hash equivalence tests passed. The final real-service
   gate passed 51 tests plus 13 migration checks, including Chromium, compact
   projection/raw equivalence, malformed cursors and exact 10-round replay on both
   storage backends. The final manual sweep also found a checkpoint boundary
   identity mismatch under Merkle mode; checkpoint capture/restore now use the
   selected committed identity, retaining canonical hashes for initial boundaries.
   Eleven checkpoint/branch tests passed, including initial and later Merkle
   boundaries and child replay. The full 100-round run passed exact replay.
   Its first cold overview exposed a projection budget bug (22.57 seconds): the
   builder discarded valid projections after half its 8 MiB budget. Corrected
   accounting and compact round metadata retain the 6,444,396-byte full-run
   projection. Thirty-one projection/overview/metric tests passed after this fix,
   including raw equivalence and overflow behavior. Rebuilding only this derived
   artifact in the disposable acceptance store reduced cold HTTP overview to
   0.515 seconds and warm overview to 0.149 seconds. Final HTTP checks returned
   all 100 points for both efficiency series; every projected metric was compared
   against raw recorded round events. Scientific records were not rewritten.

## Measurements

Single local samples, not statistical estimates. Reports are in ignored
`data/performance-audit/`; existing-run measurements do not rewrite evidence.

| Workload | Before | After |
| --- | ---: | ---: |
| Existing run: cold overview | 5.245 s | 1.890 s |
| Existing run: warm overview | 1.154 s | 0.173 s |
| Existing run: cold chart catalog | 1.451 s | 0.158 s |
| Existing run: warm chart catalog | 0.886 s | 0.159 s |
| 100-round cold overview: raw fallback → compact projection | 22.569 s | 0.515 s |
| Fresh 10-round execution | 21.6 s | 15.10 s (final file/Merkle) |

The intermediate canonical-hash execution measured 20.3 s; the first Merkle
measurement was 16.45 s. The final PostgreSQL/MinIO 10-round run measured 25.38 s
(including network storage), with chart endpoints at 42–51 ms. The equivalent
file chart endpoints measured 38–40 ms. Both exact replays passed. The initial baseline
and final Merkle run both used 285 stored commits and 729 events. Hashes differ by
explicit identity version; exact replay is verified within each version.

The 100-round execution completed in about 12.1 minutes (5.9 minutes attributed
to storage, 6.3 minutes elsewhere), with 2,374 commits and 5,872 events. Both
efficiency endpoints returned all 100 points. Exact replay passed in 454.89 seconds.
The projection-only correction was validated against this same run without
repeating the expensive simulation. This execution time is not evidence that
large-run ingestion is now fast. Final 100-round chart HTTP reads measured
0.10–0.36 seconds cold and about 0.10 seconds warm. Single samples include normal
local variance; no matching pre-change 100-round timing was captured.

## Configuration and limits

- `storage.postgres_minio.postgres.pool_max_size` defaults to 8; acquisition timeout
  is `pool_timeout_seconds` (30 seconds). Credentials still come from `.env`.
- `storage.query.projection_cache_bytes` defaults to 16 MiB per cached entry, with
  at most three entries per explorer cache. Compact recording projections stop
  at 8 MiB, including reserved envelope overhead, and fall back to raw reads
  above that limit; artifact read budgets still apply. Existing records do not require migration/backfill.
- `engine.state_identity` accepts `canonical-v1` or `merkle-v1`. Merkle identities
  carry an explicit `merkle-v1:` prefix and include record types, schema versions,
  field names, container kinds and scalar encodings. Replacing immutable subtrees
  invalidates their identity naturally; caches do not retain old state trees.
  Unsupported mutation using `object.__setattr__` is outside the frozen-record
  contract. Legacy replay retains existing strict code/environment checks.
- The file store still reads snapshot bytes once per composed request and holds
  its process lock during that read session. This preserves checksum and isolation
  guarantees; it is not a new immutable-generation disk format. Very large or
  concurrently written installations should use PostgreSQL. Full canonical
  recording serialization and validation still scale with growing state.

## Compact ingestion follow-up (2026-12-01)

Ingestion now retains the raw log's verified record references through commit
validation and query-table insertion. A private ingestion graph verifies new
definitions once, enforces reference depth and redefinition checks, streams the
original canonical logical bytes into the existing scientific/idempotency hashes,
and copies only reachable nodes into storage. SQL lookups for existing nodes are
batched. The extra encoded-node cache is capped at 16 MiB, with a 64 KiB per-node
limit and least-recently-used eviction. Large logical nodes are streamed; public reads still return detached data.
Legacy raw logs, storage encoding, scientific hash definitions, ownership checks,
commit order, and atomic publication remain unchanged. No migration is needed.

The same 4,480,306-byte, 10-round recording (285 commits, 729 events) took
4.667 seconds before and 2.345 seconds after: about 50% less wall time. These are
single local file-store samples, not a PostgreSQL throughput claim. Separate
cProfile runs fell from 12.944 to 6.513 seconds and from 14.4 million to 7.2 million
calls. Row packing fell from 6.605 to 0.003 profiled seconds. Artifact decoding and
verification now account for 2.471 profiled seconds and remain unchanged. Profiled
times include instrumentation overhead and cumulative timings overlap.

Validation was phased, with two distinct bug sweeps per implementation phase:

1. Graph helper: logical-byte/hash equivalence and bounded cache behavior;
   malformed definitions, escapes, missing references, redefinition, and cached
   depth-limit enforcement.
2. Integration: field-for-field commit/event equivalence, normal-write idempotent
   retries, legacy compatibility and detached reads; corruption/ownership/source
   failures, atomic rollback, retained raw logs and crash recovery.
3. Acceptance: file and real PostgreSQL/MinIO tests, exact replay with both state
   identity formats, checkpoint replay, and large-recording data comparison;
   final review of hashing, cache ownership, reachable-node persistence, SQL
   lookup batching, and unchanged public storage behavior.

The large-run sweep identified two follow-up corrections: the bounded cache now
evicts old entries rather than permanently retaining the first entries, and the
benchmark's event comparison advances `after_seq` rather than looking for a
cursor (the event API uses sequence pagination). Cache-eviction tests check both
the memory bound and unchanged logical hashes after eviction.

Final acceptance suites passed: 37 ingestion/graph/replay tests with real
PostgreSQL/MinIO available, plus 26 storage-contract/graph/query tests in the
preceding sweep. The disposable-service migration checks also passed (13 tests).
The 100-round ingestion measured 28.548 seconds with LRU eviction, compared with
139.425 seconds for the intermediate non-evicting compact implementation. That
comparison isolates the cache correction; it is not a pre-optimization baseline.
The final large-run comparison passed for all 2,374 commits and 5,872 event rows,
model calls, and every artifact ingested from the raw log. Comparison time is
excluded from ingestion timing. The source's separately added post-run projection
is intentionally not part of raw-log ingestion.

The database query-count test was also corrected to trace `_connection` (the
pooled path), rather than `_connect` (administrative connections). Its single-row
read assertion is unchanged.

The reusable `python -m tests.profile_ingestion` harness copies an existing raw
artifact into a fresh store, times ingestion alone, then compares commit content,
events, model calls and artifact bytes against the source. It never overwrites a
benchmark destination. `--profile` writes cProfile output; `--expanded` selects
the original expand/repack route for controlled comparisons. Local evidence is
under `data/ingestion-audit/` (ignored generated data).
