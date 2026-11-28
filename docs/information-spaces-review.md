# Two additional information-space sweeps and end-to-end verification

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Follow-up to the [three implementation phases](information-spaces-progress.md).
Scope: the complete new information-space layer and its contracts, configuration,
engine, scheduler, delivery, observer, codec/replay, plugin/CLI and storage
integration points. Existing concurrent storage/model work was preserved on the
canonical `main` checkout. No live model calls were made.

## Sweep 1: correctness and isolation

Reviewed every new production module, the engine/bootstrap/delivery changes, and
the runnable example against the documented behavior. Checked strict type and
schema boundaries; duplicate/unknown members and routes; canonical graph ordering;
source and projection identity; route filtering; cumulative delays and redaction;
authenticated actor versus system writes; transactional publication and rollback;
late/duplicate delivery and holds; and retention of legacy views and receipts.

**Finding fixed:** the example scheduled quotes at absolute times 0 and 4 even
when `EngineConfig.start_time_us` was nonzero. A regression at start 100 reproduced
the scheduling-in-the-past failure. The example now records its start time in
immutable state and schedules both quotes relative to it. Tests cover actual
subprocess run/replay and visible-arrival times at starts 0 and 100.

Added six independently calculated DAG cases: enumerate all vertex paths and
derive expected projection multiplicity, arrival times and redaction status from
path sums. They cover identity/zero delay, cumulative delays, diamond paths and
the half-open horizon without using the production routing function as an oracle.
Additional tests deliberately mutate policy views and privileged projection
callback inputs with `object.__setattr__`, proving committed sources, deliveries,
recorded views and routing remain unchanged. Mutable configuration lists are also
detached from the immutable runtime topology.

No new production routing/access/rollback defect was identified in this pass.

## Sweep 2: adversarial integration and complete workflows

Reviewed the full path from declarative configuration through installed scenario
discovery, authenticated proposals, observer notifications, state hashing,
recording, deferred ingestion, finalization, exact replay and portable export/import.
Checked that research artifacts containing originals remain inaccessible through
public/agent storage access, while permitted space projections reach their readers.

Added [an installed-style test pack](../tests/e2e/space_pack.py) and
[end-to-end tests](../tests/e2e/test_spaces_e2e.py). The fixture is discovered via a
real `quorum.scenarios` entry point; it does not patch runner dispatch or bypass
engine construction. CLI executions and reset replays run in separate processes,
with network access blocked and different Python hash seeds.

| Capability | End-to-end evidence |
|---|---|
| Configuration/discovery | Real `quorum validate/run/replay`; cyclic topology rejected before output creation. |
| Membership and permissions | Shared/private/world spaces; authorized actor write; forbidden system-space and nonmember writes; unknown-space rejection. |
| Identity and deduplication | Distinct source IDs for multiple publications in one transition; duplicate actor action rejected; reserved core action spoof rejected. |
| Projection pipelines | Exact private feed, delayed redacted public feed, chained removal to an empty payload, item-kind filter and distinct lineage. |
| Timing | Arrival-time visibility, post-decision actor writes, horizon items still pending, independent DAG path calculations. |
| Observers and holds | Member-only tape delivery; unauthorized hold yields observer error; privileged pre-delivery hold suppresses descendants; shadow mode preserves delivery. |
| Compatibility | Legacy private delivery and command receipts coexist with space items. |
| Determinism | Reordered declarations and different process hash seeds yield identical commit bytes. |
| Failure handling | Unknown redaction field fails atomically; earlier committed delivery remains; failed run replays as failed. |
| Integrity | Modified journal payload rejected; actual replay verifies every recorded commit and result. |
| Storage | Real `EngineRuns` and `EngineReplay` lifecycles on file and PostgreSQL/MinIO, successful and failed runs, raw ingestion, final artifacts and portable bundle replay. |
| Storage access | Public and agent clients cannot read researcher-only original events or snapshot artifacts. |

Initial fixture development incorrectly expected a denied actor to receive no
data at all (it legitimately receives its private rejection receipt), and expected
a failed routing transaction to undo a previously committed legacy delivery.
Assertions were corrected to enforce the actual isolation/transaction contracts.
These were test-expectation errors, not production defects. A sandbox run blocked
the Windows hard link used for atomic bundle publication; the approved rerun
outside that sandbox passed. No implementation workaround weakened publication.

## Verification

Focused correctness/example tests pass. Initial CLI/file end-to-end gate passed
five cases, with the remote case deliberately deselected pending the disposable
service harness. The storage matrix was then expanded to cover failed runs and
public/agent artifact denial on both backends.

Affected Ruff checks and full production plus example mypy pass (96 files).
Runtime `src/`, `pyproject.toml` and `uv.lock` were unchanged by this follow-up;
the example correction has its own implementation fingerprint.

Final combined regression/service gate: **569 passed**, zero failures, errors or
skips, in 329.93 seconds; **13 migration integration checks passed**. All eight
new end-to-end cases passed, including successful and failed runs on both storage
backends. The harness cleaned up its disposable PostgreSQL and MinIO services.

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/core tests/toy tests/market tests/e2e/test_spaces_e2e.py tests/e2e/test_framework_e2e.py tests/e2e/test_market_e2e.py tests/test_engine_backend_lifecycle.py tests/test_engine_backend_recording.py tests/test_engine_backend_replay.py tests/test_raw_recording.py tests/test_postgres_recording.py tests/test_bundles.py tests/test_storage_e2e.py --basetemp=data/spaces-additional-sweeps --junitxml=data/spaces-additional-sweeps.xml --durations=10 -q
```

The JUnit counts and all eight new E2E entries were read back independently.
Evidence remains in ignored local `data/` paths. This was a broad regression gate
for the feature and its integrations, not a fresh whole-repository run. The prior
full-window E1 and browser results are recorded in the phase progress document.
No further production defect was identified in the second sweep.
