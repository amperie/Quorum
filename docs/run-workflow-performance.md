# Run workflow performance audit

Date: 2026-11-29. Two sweeps covered simulation, durable recording, database
reads, and the explorer API used by both efficiency charts. Measurements use
the ten scripted agents in `market_allocative_efficiency.yaml`; no model calls.

## Sweep 1: repeated traversal and file-store reads

The initial ten-round CPU profile spent 27.10 seconds recursively checking
immutability, 15.26 seconds serializing records, and 6.97 seconds copying them
(inclusive timings; profiling itself adds substantial overhead).

- Cache dataclass field names and validate shared record subtrees once per
  construction. Keep strict field validation and rejection of mutable values.
- Encode shared record subtrees once per `dumps` call. Public `encode` still
  returns independent mutable containers; canonical bytes remain unchanged.
- Copy records directly, retaining separate objects at untrusted hook
  boundaries, shared-reference structure, slots, and diagnostic attributes.
- Reuse decoded file-journal frames only after rereading and comparing their
  exact bytes. Retain checksum, sequence, and chain checks for changed frames.
  Compact at 64 MiB as well as the existing 32-transaction threshold.
- Reuse persisted round-series calculations across descriptors and chart
  requests for the same pinned view. Validate the view before and after use;
  return independent copies. Cache at most three results, each limited to
  10,000 points and 8 MiB of JSON. Include the inspection budget in the key.

## Sweep 2: recording and PostgreSQL query plans

- Serialize each raw frame body once, using those same canonical bytes for
  hashing and writing. Preserve durable receipts, fsync, and failure semantics.
- Reuse event encodings already contained in the encoded engine commit.
- Use PostgreSQL's existing generated event columns in time, sequence, and
  filter predicates. Preserve pinned cutoffs, access checks, and pagination.
  No schema migration is required.

The measured round-metrics query changed from a sequential scan (6.813 ms,
315 shared-buffer hits) to the existing `events_type` index (0.064 ms,
12 shared-buffer hits), returning the same ten rows. This is a SQL sample,
not a claim that the entire UI became 100 times faster.

## Measured results

Controlled ten-round file-backend comparison against the affected modules
from `46e7d0c03da5f7d8433f707a6470bbfe1a175758`:

| Operation | Before | After sweep 2 |
| --- | ---: | ---: |
| Complete run | 29.340 s | 17.037 s |
| Simulation, including recording calls | 18.546 s | 12.239 s |
| Timed storage calls across run | 11.155 s | 5.571 s |
| Cold overview API | 5.564 s | 0.824 s |
| Warm cumulative efficiency API | 1.432 s | 0.107 s |
| Warm last-slice efficiency API | 1.450 s | 0.103 s |
| Storage calls across measured UI requests | 20.073 s | 1.882 s |

Simulation and storage timings overlap; do not add them. These are local
single samples, not statistical throughput estimates. Both runs produced
final hash `a158103ae1d8238bda58c160dee0f5184b05cace82f8e60fb26489d0d4066f4a`.
Exact replay also reproduced it after the changes.

The separate PostgreSQL/MinIO ten-round run completed in 23.116 seconds,
including 11.961 seconds in storage calls. Its cold overview took 1.205 seconds
and warm cumulative chart request 0.213 seconds. Exact replay passed there too.

### Full 100-round scale gate

The complete ten-agent run finished in **946.598 seconds (15.78 minutes)**:
674.517 seconds in simulation including recording, and 339.920 seconds in
storage operations across the run. Recording-session sealing/ingestion accounted
for 217.952 seconds; the raw audit file was 468,026,415 bytes. The prior acceptance
recorded 1861.2 seconds total and 778.0 seconds in storage. That historical
comparison suggests roughly half the elapsed time, but is not a controlled pair.

All ten cold/warm API requests succeeded, and each efficiency series contained
100 points. Cold overview took **48.627 seconds**, warm overview 4.028 seconds,
and the warm cumulative/last-slice requests 1.816/1.877 seconds. Cold activity
took 1.878 seconds. This is a material remaining usability limitation: the
file-backed first overview is still too slow at this size. The 31 evidence
queries across the measured requests consumed 43.272 seconds; view validation
consumed another 23.025 seconds across 39 calls. Snapshot rereads and evidence
assembly need further architectural work for consistently fast large-run reads.

This scale gate measures file storage, not 100-round PostgreSQL throughput.
Full-size replay was not repeated; exact replay validation covers the ten-round
runs on both backends. The last copy-order and cache-budget safeguards were
validated by the final focused tests after this long-lived benchmark process
loaded its modules; they do not change recorded scientific results.

## Validation

- Broad core/storage/recording/metrics regression: 375 passed, one expected
  service-dependent skip, one replay fingerprint rejection during concurrent
  source edits. A subsequent dedicated replay/raw/metrics run passed all 34
  tests without weakening the fingerprint check.
- PostgreSQL/MinIO, file, browser efficiency charts, recording, and metrics:
  53 passed, plus 13 migration checks. Disposable services were stopped.
- Final copy-isolation, engine, agent, space, metrics, and raw-recording checks
  after the second review: 80 passed.
- Ruff passed for affected Python files; mypy passed for all 119 source files.
- Cache tests cover external journal changes, checksum corruption, failed-write
  isolation, invalidated read views, changed inspection limits, and mutation of
  returned series. Serialization tests cover exact canonical frame bytes and
  record digests. No latency thresholds are asserted in correctness tests.

## Reproduce

From the repository root, use a fresh output filename for each file-store run:

```powershell
.venv/Scripts/python.exe -m tests.profile_workflow --rounds 10 --output data/performance-audit/new-before.json --baseline-ref 46e7d0c03da5f7d8433f707a6470bbfe1a175758
.venv/Scripts/python.exe -m tests.profile_workflow --rounds 10 --output data/performance-audit/new-after.json --replay
.venv/Scripts/python.exe -m tests.profile_workflow --rounds 100 --output data/performance-audit/new-full.json
$env:QUORUM_PERFORMANCE_AUDIT = '1'
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/test_workflow_performance.py -q
```

The baseline loader reads historical modules in memory without switching the
checkout. The surrounding code remains current, so record the revision when
repeating comparisons. Reports include per-operation storage timings, API
latency/response sizes, replay results when requested, and SQL plans for the
service test. Generated stores and reports stay in ignored `data/`.

## Remaining limits

Growing state still makes full canonical state hashing and durable recording
more expensive over long runs. The file backend still reads and compares bytes
to detect external modification. PostgreSQL operations still incur connection
overhead. This audit does not introduce connection pooling or alter simulation
history semantics. The API timings measure server responses; browser tests
verify chart behavior, not browser frame-rate or WAN latency.
