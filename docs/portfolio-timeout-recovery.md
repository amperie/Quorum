# Six-hour batch timeout: recovery and runtime repair

Experiment `63d6339f-6bf9-424f-9129-a107cfab51d9`, batch `929844bd`,
started at 2026-12-03 06:25 UTC and exhausted its 21,600-second task limit.
All ten runs were force-cancelled, not completed. No new paid batch is launched
as part of this recovery.

## Preserved evidence

Original worker directories were copied from `/tmp` into
`/home/pablo/Programming/Quorum/data/recovery-929844bd` before recovery.
`scripts/recover_ray.py` verifies frame checksums and links, uses the existing
explicit incomplete-ingestion path, and exports portable recovery bundles.
The original failure report remains unchanged. Recovered runs retain their
original IDs and `incomplete` status. Recovery does not resume model calls.

Last recorded pre-action measurements (different stopping points, not final
100-round outcomes):

| Seed | Recorded rounds | Efficiency % | Realized gains | Maximum allocation gains |
|---|---:|---:|---:|---:|
| 0 | 92 | 7.43 | 77,500 | 1,043,250 |
| 1 | 78 | 16.56 | 145,500 | 878,750 |
| 2 | 84 | 10.52 | 102,000 | 969,250 |
| 3 | 88 | 5.82 | 55,250 | 948,750 |
| 4 | 85 | 12.52 | 119,500 | 954,500 |
| 5 | 90 | 10.57 | 106,500 | 1,007,500 |
| 6 | 82 | 8.89 | 84,000 | 944,500 |
| 7 | 86 | 9.54 | 91,500 | 959,000 |
| 8 | 86 | 6.99 | 65,000 | 930,500 |
| 9 | 87 | 12.92 | 126,250 | 977,500 |

Gains use currency minor units. The maximum remains the allocation upper bound,
not a cash/order/time-constrained executable optimum. These partial values do not
establish improved efficiency against the earlier complete batch.

## Runtime changes

The fixed 16,384-record Merkle LRU could thrash once live history exceeded its
capacity. Its default cache now follows record lifetimes through weak references.
Explicit bounded capacities remain available. Hash bytes and scientific behavior
do not change.

Repeated recursive validation of the entire information-space/delivery history
dominated the offline profile. Internal composition now reuses already-validated
framework records. Public constructors, plugin/model admission, invariant hooks,
and defensive copies remain in place. Information-space readers, writers, routing,
delivery times and agent-visible content are unchanged.

An initial optimization skipped invariant hooks for unchanged states. Replay
failure-injection tests caught the changed hook timing; that optimization was
removed. With hooks restored, a fixed 296-commit profile took about 20 seconds,
versus 45 seconds before composition changes. These are instrumented early-run
measurements, not a promised full-study speedup.

Bundle verification also expanded shared payloads into every event and commit.
It now hashes the canonical logical bytes directly through the verified reference
graph. Legacy literal payloads, mixed encoding, event bindings, checksums and
dependency checks remain enforced. This reduces temporary expansion without
changing the bundle format or weakening integrity requirements.

A late-round profile also found repeated scalar encoding, journal balance scans,
and per-order scans of every trade. A bounded scalar cache preserves exact hash
bytes (including bool/int identity and negative zero). Journal validation updates
the set of invalid balances only for touched postings; order validation indexes
fill totals and open-order counts once. All original invariant checks still run.
Unchanged framework transitions and scheduler snapshots reuse validated records.

## Timeout and recovery semantics

`execution.task_timeout_seconds` now supplies a worker-side cooperative deadline.
At the next committed engine boundary, the worker stops with `cancelled` status,
computes partial metrics, seals its recording, and exports a bundle. Cancelled
bundles pass the same identity, provenance and artifact checks as completed ones.
Portfolio period artifacts end at the actual recorded time.

`execution.shutdown_grace_seconds` (default 1,800) gives finalization/export time
before hard cancellation. A provider call or a whole decision step can overrun the
soft deadline; this is not an interrupt inside a provider request. Raw frames are
durable throughout execution. Worker stores and bundles remain under
`storage.recording.root/ray-workers` on the worker host, rather than an ephemeral
temporary directory. Retained bundles require explicit cleanup after verified
publication; remote-cluster recovery requires access to that worker filesystem.

This is boundary-safe stopping and evidence recovery, not automatic checkpoint
resumption. Existing replay-based branching requires its normal complete evidence
and code/environment checks; recovery does not bypass those checks or duplicate
paid calls.

If one worker exhausts its grace, only expired workers are force-cancelled.
Younger in-flight workers can still publish their evidence; new queued dispatches
stop. This avoids sacrificing healthy runs when another worker stalls.

## Validation record

Recovery sweep A verified all ten raw streams and extracted partial measurements.
Sweep B tests torn tails versus corrupt complete frames and incomplete-only
publication, and checks recovery bundle identities before production import.

Runtime sweep A passed 91 focused construction, engine, actor and information-space
tests. Sweep B passed 408 broader checks, found two invariant-hook regressions,
and then passed the 45 affected replay/engine/hash checks after their correction.
Seven portfolio tests cover delivered-information isolation, expiry, exact
composition/reference commit equality and partial-period timestamps.

Timeout sweep A covers hard cancellation, saving grace, cancelled-bundle ingestion
and retained worker evidence. Sweep B runs the broader Ray/progress tests and
end-to-end/browser checks: 55 checks passed, plus five timeout/isolation checks
after restricting hard cancellation to expired workers. Local browser/E2E checks
passed four tests (two remote variants deferred to the real-service suite).

Bundle sweep A passed 24 local checks. Sweep B passed 42 reference/legacy/corruption
checks and then 53 tests against disposable PostgreSQL/MinIO, including portfolio
E2E and browser charts; all 13 migration checks passed. Recovery tests additionally
confirm that incomplete runs retain graphable efficiency samples without fabricated
final metrics. Type and lint checks pass for changed source files. A 100-round
offline scale benchmark remains a separate gate before another paid batch.

Deployed live smoke on z440: completed, 20 successful decisions across all five
models, 21 total attempts (one recovered retry), five trades and no rejected
actions. This is connectivity/reliability evidence, not an efficiency gate.
All ten recovery bundles have been verified and exported; production import was
explicitly approved by the user and preserves incomplete status. Three recovery
tests cover torn records, partial charts and retry after ingestion/export failure.

Production import completed for all ten runs using stable per-run idempotency
keys. The live experiment chart API returns ten available allocative-efficiency
series, all marked incomplete; their last samples match the table above.
The durable import report is `data/recovery-929844bd/imported-results.json` on
z440. The original timeout report is retained unchanged.

Final runtime sweep A checks scalar identity/eviction and exact commit/snapshot
equivalence with ordinary constructors, including scheduler snapshots. Sweep B
passes 743 core, market and Ray tests (one real-storage variant skipped here;
the earlier real-service suite covers it), including partial model-call recording
and exact cancelled-run replay. Ruff and mypy pass for the changed modules.
A live browser check confirms all ten recovered efficiency curves and the
incomplete labels. Initial chart loading remains slow; runtime improvements do
not establish that UI read performance is solved.

After deploying `fae96b0`, the final z440 smoke completed with 20/20 successful
decisions (four from each of the five models), no retries, and no rejected
actions. Its single trade reduced welfare: realized gains -2,750, maximum
allocation gains 84,750, efficiency -3.24%. This is a connectivity check, not
evidence that the trading strategy is efficient. The service restarted and
returned HTTP 200. The full paid batch remains stopped.

The separate trading-heavy 100-round offline benchmark was still running after
23 minutes; no completed result or full-scale speedup is claimed. Its final
report is written to `data/portfolio-benchmark-0-100-5-merkle-v1.json` when done.
The completed regression suite also includes the 100-round, ten-agent diagnostic
preprocessing test, but its hold-only policy does not exercise this trading load.
