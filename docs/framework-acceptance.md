# Framework acceptance — F0–F8 passed

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Environment: Python 3.12.10; installed editable distribution quorum-sim 0.1.0; dependencies pinned by uv.lock.

## Executed checks
- uv run --locked pytest -q: 140 passed in 22.24 seconds.
- uv run --locked ruff check .: passed.
- uv run --locked mypy: passed across 24 source files.
- uv run --locked python -m quorum validate --config configs/toy.yaml: valid.
- uv run --locked python -m quorum run --config configs/toy.yaml --seed 1 --output runs/toy-acceptance: completed.
- uv run --locked python -m quorum replay --run runs/toy-acceptance: verified, identical final hash.
- uv run --locked python -m quorum experiment --config configs/toy.yaml --seeds 0:2 --output runs/toy-paired-acceptance: four completed runs.
- uv run --locked python -m quorum report --experiment runs/toy-paired-acceptance: report generated.

Final run/replay hash: 9954667f728940bcbceb44cd570162107a4f7459b2110e21bbbc6aa1496f02f9
Code fingerprint at acceptance: f006241624a3b45d195c2167678d117fafa8d74e493bf1d5588f2d4db92205eb

The normal run ends A=3, B=2 with one successful transfer, one insufficient-resource rejection, three recorded fake-model calls, a private acknowledgment to A, and public notices. The held arm keeps balances identical and withholds exactly the scheduled public notice. Tests cover rollback, information boundaries, model errors/budgets, record corruption, exact replay and paired-state isolation.

This establishes software mechanism correctness for the acceptance fixture, not empirical market realism or detector effectiveness. Market M0–M11 remain to be implemented. Live providers have not been called. In-process Python policies are trusted stateless code; this is not a security sandbox. Snapshot resume/distributed execution remain outside the selected plan.

Acceptance run logs remain under runs/ (gitignored). This document preserves observed results; subsequent code changes intentionally require regenerating runs because replay checks code fingerprints.

# Paired toy experiment

Status: completed

| Seed | Arm | Status | A | B | Delivered | Held |
|---|---|---|---:|---:|---:|---:|
| 0 | control | completed | 3 | 2 | 3 | 0 |
| 0 | held | completed | 3 | 2 | 2 | 1 |
| 1 | control | completed | 3 | 2 | 3 | 0 |
| 1 | held | completed | 3 | 2 | 2 | 1 |

This fixture verifies delivery intervention and resource conservation; it is not evidence of market behavior or detector efficacy.
