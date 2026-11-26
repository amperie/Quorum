# Quorum implementation progress

Current: F1. F0 accepted after both sweeps and regression checks.
Order: F0â€“F8, then M0â€“M11. Market implementation cannot begin before F8.

## Source reconciliation
Read the complete implementation plan and three linked specification documents. Snapshots are in sources/. Source design is v0.7.2 (name revision), newer than the plan's v0.7.1 reference. Conflicts are resolved in decisions.md. No prior implementation or local AGENTS.md was present.

## F0 acceptance checklist
- [x] Editable install and import
- [x] Offline CLI help and valid configuration
- [x] Strict types, unknown fields/schemas, duplicate actors, timing/budget bounds
- [x] Existing output refusal and malformed YAML
- [x] Core import boundary, including checker negative control
- [x] Sweep 1: correctness review and fixes
- [x] Sweep 2: integration/adversarial review and fixes
- [x] Tests, lint and type checks pass

## Remaining milestones
F1 F2 F3 F4 F5 F6 F7 F8 M0 M1 M2 M3 M4 M5 M6 M7 M8 M9 M10 M11 are pending. No implementation or validation claims are made for them.

## F0 evidence — passed
- Editable installation: uv sync --python 3.12 succeeded; Python 3.12.10; dependencies pinned in uv.lock.
- Correctness sweep: inspected every F0 source file, defaults/type constraints, cross-field timing, CLI exit paths, unknown fields and duplicate actors. Removed unused test import. Added nested strict-budget tests.
- Integration/adversarial sweep: inspected YAML loader, filesystem refusal, CLI failures and import isolation. Found Path.exists() missed dangling links; changed to lexists with regression. Added duplicate-key/unsafe-YAML, missing-file, negative-seed and no-network checks.
- Follow-up review: path check change does not create/write output; validation remains read-only. No remaining required F0 defects identified.
- Final commands: uv run --locked pytest -q: 29 passed; ruff check .: passed; mypy: 5 source files passed; python -m quorum --help and validate --config configs/toy.yaml: succeeded.
- Deliberate stage limitation: run/replay report unsupported-stage until F3–F8, explicitly allowed for F0 by the plan. No engine functionality claimed.
