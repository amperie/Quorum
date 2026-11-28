# Project-wide bug sweeps before publication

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
