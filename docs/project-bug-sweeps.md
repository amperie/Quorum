# Project-wide bug sweeps before publication

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Date: 2026-11-27. Canonical checkout: `E:/Programming/agent_swarm/Quorum`, branch
`main`. Includes the existing uncommitted information-space, raw-recording,
storage-performance and model-retry changes. Related storage chat was idle;
its implementation was preserved.

## Pass 1: correctness, boundaries and persistence

Reviewed engine transactions, scheduler ordering and limits, agent/observer
isolation, strict configuration, model dispatch/budgets/retry accounting,
recording/replay, both storage adapters, raw ingestion and portable bundles.
Market matching, clearing, margin/risk, corporate scheduling and conservation
contracts were checked against their existing regression coverage.

Two confirmed defects were reproduced before their fixes:

- A gateway deadline stopped retries but allowed a later decision to dispatch
  another worker when `stop_on_error` was false. The gateway now halts after an
  uncertain in-flight deadline regardless of that option. The added cases cover
  both settings, one dispatched call, the later blocked decision and exact replay.
  This bounds dispatch; it does not claim to forcibly cancel Python threads.
- A bundle with a non-object JSON manifest raised `AttributeError` instead of the
  storage integrity error handled by callers. Five malformed shapes now fail
  before catalog mutation. Bundle format and table-container checks are explicit.

The focused model/bundle gate passed 54 tests (one remote case deferred to the
full service harness).

## Pass 2: cross-component and adversarial behavior

Rechecked the fixes and reviewed plugin discovery/export, CLI error handling,
backend execution/finalization/replay, query access, explorer HTTP/browser flows,
recorded perspectives and comparisons, E1 metrics/reporting, and migration/test
harness boundaries. Existing corruption, spoofing, rollback, storage fencing,
market conservation and full-window E1 cases are included in the final suite.

One additional confirmed defect was reproduced: plugin exports could use
storage-owned names. In particular, `final_state.json` could overwrite the real
snapshot in the service artifact mapping. The common exporter now reserves the
snapshot, initial/final manifests, timing and raw recording filenames. Six new
cases cover these names and case folding. Other names retain existing behavior.

Repository-wide Ruff debt was cleaned up: import ordering and unused imports or
bindings. Pytest fixture imports are explicit re-exports so cleanup does not
remove fixture registration. No unrelated implementation was replaced.
The focused extension/model/bundle/HTTP gate passed 73 tests (five remote cases
deferred to the full harness). Whole-repository Ruff and production mypy pass.

## Final acceptance

Full suite passed with disposable PostgreSQL/MinIO and browser support:

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml --basetemp=data/project-final-sweeps --junitxml=data/project-final-sweeps.xml --durations=15 -q
```

Result: **801 tests and 20 subtests passed in 3010.61 seconds**, with zero failures,
errors or skips. All **13 migration integration tests** passed. All 15 paired E1
runs and exact replays, full-window routing/retry checks, information-space E2E,
both storage backends and real-browser tests passed. The harness cleaned up its
disposable services. JUnit was read back independently: 821 total entries, zero
failures/errors/skips. Evidence is retained locally in ignored `data/` paths.

Runtime source stayed frozen throughout that full run, fingerprint
`6d93bffc14a1110cc098adc9add572ec200a50a779d43008f97c6347fd3718d6`.
The final staged whitespace check then found malformed line endings in the
previously untracked performance document and an extra blank line at EOF in
`raw_store.py`. Both were normalized without changing executable statements.
The resulting fingerprint is
`83bcdb033baecf6a55ac2ddfd76d083d2e0d3fa21392adf927b7d9cdcb9b0b43`;
all **12 raw-recording/example run-and-replay tests** passed afterward:

```powershell
.venv/Scripts/python.exe -m pytest tests/test_raw_recording.py tests/core/test_space_example.py --basetemp=data/project-final-format-check -q
```

Whole-repository Ruff, production/example mypy (96 files), and staged whitespace
checks pass. No second full-suite execution is claimed after that EOF-only change.
No paid provider calls were made; live-provider acceptance remains a separate
open gate. A passing suite is evidence of tested behavior, not a claim that every
possible defect has been eliminated.

## Additional full-project sweep

Follow-up from clean `main` at `580f968`. The related storage chat was idle.
Reviewed boundary behavior across provider errors/budgets, codec/configuration,
experiment orchestration, scheduling/delivery and information spaces, market
auctions/corporate actions, recordings/replay, database query limits, deletion
fencing, and UI process management. Existing scenario, storage and browser
regressions are included in a new full-suite run.

Three confirmed defects were reproduced before fixing them:

1. HTTP error headers could arrive within the deadline, but the caller then read
   the error body outside it. A deliberately blocked response stream reproduced
   the hang. Error-body reads and sanitization now run in the existing worker,
   under the gateway deadline. The regression uses real thread synchronization,
   checks the timeout and subsequent dispatch halt, closes the stream, and verifies
   exact replay without network access.
2. Generic JSON errors and non-object JSON bodies overwrote a retryable HTTP 503
   classification with a permanent response-format error. Three regression shapes
   now preserve the HTTP classification, while recognized provider diagnostics
   retain their existing precedence. Raw error text remains excluded from records.
3. Explorer `_read_rows` called `values()` before checking its scan budget.
   PostgreSQL therefore fetched and copied the entire table before rejecting it.
   The size check now precedes materialization. Both backend fixture cases verify
   rejection without invoking the table's row loader.

The initial reproducer failed all five selected cases as expected. After fixes,
67 focused model/provider/explorer cases passed; all 21 retry/deadline cases passed
after adding the new deadline replay assertions. No other confirmed defect was
identified in the reviewed paths.

Full acceptance passed:

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml --basetemp=data/project-next-full --junitxml=data/project-next-full.xml --durations=15 -q
```

Result: **807 tests and 20 subtests passed** in 3037.97 seconds, with no failures,
errors or skips. All **13 migration integration tests** also passed. This includes
all 15 paired E1 runs and exact replays, full-window routing/retry checks,
information-space E2E, both storage backends, and browser tests. Independently
reading JUnit confirmed 827 entries and zero failures/errors/skips. The harness
exited successfully and cleaned up both disposable services.

Whole-repository Ruff and production/example mypy (96 files) passed. Source
remained unchanged during the full suite; its fingerprint is
`17aff527e45e794698bf7d9d8079e324b76ddb8b94963245b5118ad363ca160a`.
No paid provider calls are part of this validation.
