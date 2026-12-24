# AI-first UX execution ledger

Branch `refactor/ai-first-ux`, baseline `a5fe9ee5c72ac35c75cf0bc4b85931739dc8cd2d` (main `c1c16159b2e6ea62686a4d6f78a51aae0d3494a6`). Owner authorized isolated Linux checkout. No production data or real model calls; no merge. All acceptance gates require actual evidence.

## Phase 0 — baseline and IA (2026-12-23, local time)

### Sweep A: source inventory and contract audit

Installed entry points: market, E1, toy transfer, communication, cooperative, cooperative scheduling, cooperative coding. Existing v1 `ScenarioPresentation`, `PanelDescription`, `EventSummary`, `OutcomeReport`, artifact/metric scope and `ReadView` contracts remain authoritative. The optional `ScenarioPlugin.presentation()` and `StoryService.summary()` already normalize metric definitions/availability and exact values from pinned evidence. The `/experiment-summary` and `/runs/{id}/views`, `/run-summary`, `/panels`, `/outcomes`, `/final-state-details` and current navigation/deep links must remain intact. `CriticalAnalysis.coverage` and materialization jobs are not equivalent to full history. Do not alter replay fingerprints or domain logic to implement presentation. Existing source audit in proposal §6.2 reconfirmed: full/critical runs, summary registry, task panel, experiment diagnostics, chart pending metrics, inspection labels and diagnostics/backfill/analysis bundle routes contain market-specific assumptions. Existing architecture test protects storage access only. Adapter exceptions must be confined to composition/compatibility.

### Sweep B: independent behavior and baseline

- Locked dependencies installed via `uv sync --locked --extra web --extra postgres`; Python 3.12.16, Node 24.24.0, Playwright 1.65.2. Playwright CDN browser download denied (403); actual Chromium 158.0.8127.0 executable explicitly injected by local test runner (outside tracked code), not represented as the bundled Chromium 159. No test assertion changed. Real localhost navigation works.
- Frontend `npm ci`, `npm run check`, `npm test` (28 passed), `npm run build`, `npm run test:browser-assets` passed.
- `pytest tests/core -q --maxfail=5`: 418 passed, 2 skipped (remote PostgreSQL/MinIO config absent). Single file-backend real-browser login/deep-link persistence test: 1 passed. Full default test collection has duplicate unqualified test module basenames (`test_contracts`, `test_experiments`); importlib mode also fails sibling imports. Partition suites by directory, do not hide collection errors. Existing global Ruff reports 29 errors; pre-existing mypy issues in communication and other modules; not fixed by weakening tests. Remote backend, live providers and full baseline E2E NOT VERIFIED.
- Actual browser screenshots on real local file recordings: `runs/ux-baseline/baseline-{list,toy,market}.png` and `baseline-{toy,market}-mobile.png`; no page errors, zero page-level horizontal overflow at 390 px; baseline market config `tests/market/fixtures/efficiency_two_agents.yaml`, seed 7 baseline, 9 samples, 4 shares, 65.3846% capture from $6.80 / $10.40; toy config `configs/toy.yaml`, seed 0 paired control/held (3 rounds). Loading screenshot not proof the entire UI finished loading. Do not commit raw run data/large screenshots. Actual 1440×900 visual review: primary result is below extensive controls, trading timeline and equal-weight cards; status/metadata overly prominent and repeated source/scope labels; toy overview prioritizes timeline rather than answer. No independent reviewer or final rubric completed yet.

### IA alternatives and selected direction

1. Flat equal-priority metric cards (current): simple mapping but primary answer buried and raw schema dictates hierarchy. Rejected.
2. Dedicated analysis sections as a separate workbench: focused but adds duplicated navigation and context switching; preserve deep links but avoid another shell. Rejected as default.
3. Outcome-first common workspace: research question + concise headline and caveat, supporting measurements, progressive details, then contextual timeline/participant views; persistent run/arm, scope, evidence and existing navigation. Selected for incremental implementation; desktop and mobile stack the same semantic order. Pack declares priority, metric applicability, question, domain views; host never infers from field names or computes scientific effect. No breaking default rollout approved on main.

| Researcher question | Answer/interaction | Independent oracle and test |
|---|---|---|
| What ran, is evidence usable? | Experiment/run breadcrumbs, status and coverage, visible condition/seed | captured read view and manifest; login, switch run, reload |
| What happened in this run? | Pack-declared primary outcome, supporting metrics in context, explicitly missing reasons | persisted unique metric/definition and scope; independent value checks, no zero from null |
| What changed between conditions? | Existing supported comparison, condition and paired seed/eligibility | exact stored measurements and experiment summary; incompatible comparisons remain unavailable |
| What did agent see and when? | Recorded observations/delivery, distinguish proposal from execution; source evidence | actual view/receipt and event coordinates; inspect scoped record, not raw unscoped output |
| Market: what gains were captured vs available? | Allocative efficiency / realized and benchmark gains, then trading details | fixture seed 7, independent numerator/denominator; 65.38%, not treatment effect |
| E1: what does each intervention change? | paired outcome evidence, seed/mode and delivery scope | existing E1 metrics/replay reference tests |
| Toy/communication: did information reach its recipient? | outcome/recorded information-space receipt; held vs delivered | recorded delivery events, not inference from publication |
| Cooperative/scheduling: did a valid result emerge? | accepted/failed/revised task and schedule where recorded | published task artifacts, evaluator checks and lineage |
| Coding: which submissions passed recorded checks? | task outcome and selected diff, version lineage | exact recorded evaluation artifact |
| Where did this answer come from? | technical evidence, recorded metric definition/artifact; no replay to reconstruct missing evidence | pinned read context; artifact/metric ID, source/version, authorization |

### Gate status

Baseline evidence obtained in actual Chromium and core tests, but global baseline collection/quality and remote verification are not green. Initial design selected from existing commissioned constraints; independent UX critics and broader browser baseline pending. Continue with additive, reversible implementation on isolated branch only; do not declare completion or merge until unresolved critical/high blockers fixed and final validation passes. Record original versus introduced issues separately.

Broader baseline browser test selection stopped at 5 existing failures (10 passed, 30 deselected, 208s), all in `test_explorer_browser.py`: experiment charts overlay, efficiency timeline axis, run details elapsed/planned facts, branch path label, discovery button selector. Some rely on older URL/selector expectations; root cause not assumed. Baseline mypy after PostgreSQL extras: 10 errors in 3 pre-existing files. Scope: no code changes to these original tests or unrelated scientific runtime. Never interpret this baseline as green.

## Phase 1 — initial contract/adapter implementation

Implemented strict additive `quorum.presentation/2` for overview metric answers with frozen bounded Pydantic records and versioned run/revision, question, declaration-based priority, explicit missingness, typed evidence source, field/section identity and model-reference validation. New optional `ScenarioPlugin.research_view(config)` returns `ViewDefinition`; v1 adapters preserve the existing headline and question; unavailable or malformed optional declarations fall back without changing v1. `StoryService.summary()` adds `research_views` keyed by run ID, based on already independently verified v1 metric outcomes (no re-execution or scientific recalculation). Generated JSON schemas (`docs/schemas/research-view-v2.json`, `research-view-definition.json`) and TypeScript source from Python; `scripts/generate_research_presentation.py --check`. Scope limitation: this first schema covers metric overview only, not all semantic families in the full proposal. No matching full phase gate claim.

- Sweep A (static/contract): reviewed additive field, existing `presentation()`/version handling, pinned view, exact metric source, primary/context ordering and malformed/empty legacy definition; corrected optional legacy failure path. Targeted Ruff and mypy (3 files) pass; schema drift check passes.
- Sweep B (dynamic): `pytest tests/test_research_presentation.py tests/test_presentation.py tests/test_story.py -q -k 'not postgres_minio' --maxfail=3`: 56 passed. Verified zero, negative, null/reason, boolean/NaN/infinity/string rejection, unknown declaration fallback and invalid reference/disclosure; old presentation/story tests unchanged. Full baseline remains non-green, remote backend and other semantic families NOT VERIFIED.
