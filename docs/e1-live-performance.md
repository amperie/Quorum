# Live E1 timing - 2026-11-27

The reviewed reliability fixes were committed and pushed to `main` as `8346d5f`.
The subsequent Nova Micro experiment used the existing seed-0, five-arm recipe,
full 50-interval horizon, AWS `us-west-2`, and file storage in `data/quorum`.
The planned 254 calls had a configured conservative total bound of $0.81586176.

## Attempt and outcome

Experiment `f8e67c85-5a14-4a63-997a-ed1a3bbf4195` passed both live smoke calls,
then completed clean control with 50 successful calls, known usage, the complete
primary window, and exact offline replay. Clean-control run:
`07ff7ca2-e2b5-59a7-8276-5885e2c8475f`.

Concurrent edits to web runtime files changed the implementation fingerprint after
that arm. The source-stability guard stopped the study with `ValueError`; the
remaining four arms were not attempted. This is partial evidence, not a completed
five-arm experiment or ten-seed acceptance pilot. The user requested waiting for
the other work before restarting. No live calls remain running.

The original fingerprint was
`17aff527e45e794698bf7d9d8079e324b76ddb8b94963245b5118ad363ca160a`.
All 52 dispatched calls succeeded. Recorded usage totals 57,633 tokens; its cost
at the configured conservative rates is $0.00445095, not actual AWS billing.
Plan, validation and reports remain stored as experiment artifacts; extracted
copies are in ignored `data/live-nova-f8e67c85/`.

## Clean-control wall-clock breakdown

| Component | Execution seconds | Replay seconds |
|---|---:|---:|
| Model calls | 59.40 | 0 |
| Storage API | 20.11 | 82.64 |
| Other execution | 109.03 | 100.62 |
| Total measured stage | 188.54 | 183.26 |

Execution was approximately 31.5% model calls, 10.7% storage and 57.8% other work.
The 172.87-second simulation subtotal includes model and recording work; it must
not be added to those components. There was no retry wait. Commit appends took
4.56 seconds for 784 commits. Recording setup/closing/ingestion took 6.69 seconds.
These timings show the append-first recording path is inexpensive in this arm.
The residual category is not a function-level profile; it does not establish
which simulation algorithms dominate.

Replay spent 68.53 seconds on 113 artifact reads and 10.24 seconds on 15 event
reads. Storage accounted for approximately 45.1% of replay time. The two measured
stages total 371.80 seconds; this excludes smoke, orchestration, separate evidence
inspection and report publication, so it is not total experiment wall time.
Two concurrent read-only timing-artifact inspections may have added file-lock or
I/O contention; this was a diagnostic run, not an isolated benchmark.

## Post-run sample and remaining work

A 20-second, 20 Hz idle-inclusive py-spy sample captured 399 main-thread samples
with no sampling errors. Despite the local filename
`data/live-nova-replay-profile.json`, its stacks show final report/artifact
publication, not replay. Of 19.95 sampled seconds, 15.10 were inside file-store
transaction loading and 4.95 inside experiment reporting. JSON decoding was the
leaf frame for 8.95 seconds. Inclusive stack times overlap and are not additive.

The remaining performance targets are query-side artifact/event loading and
post-run catalog/report work, plus profiling the simulation's residual time.
The storage fixes did not eliminate all whole-snapshot/query overhead. No new
performance implementation was made during this attempt. Finish concurrent work,
obtain a stable source window, then restart all five arms and aggregate their
timings before claiming a complete live result or end-to-end speedup.
