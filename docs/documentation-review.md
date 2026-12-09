# Documentation audit and AI pack-authoring review

## December 8 runtime documentation refresh

Updated the maintained READMEs, runtime/API and pack-author contracts,
configuration/market/provider guides, information-space contracts, recording and
branching guidance, UI instructions, and validation indexes against the implemented
runtime. Clarified that existing runs retain their recorded evidence and new runs
are needed to exercise newly configured descriptions and looping agents.

Corrected outdated adapter ownership and Bedrock credential-chain instructions;
the current Bedrock adapter requires a bearer token. Added within-turn history
versus cross-turn memory distinctions, per-turn versus gateway budget semantics,
and proposed effects versus executed actions. Refreshed run/market/E1 JSON schemas
and published runtime-limit and market-model-agent parameter schemas from current
Pydantic models. Local links and schema equality are checked separately from
application tests. No paid provider calls or application behavior changes belong
to this documentation refresh. Original exports and dated test reports retain
their historical attribution.

Validation: 32 updated Markdown files, 252 local links, 15 section anchors,
all six schema/model comparisons, and patch whitespace checks passed. The offline
space-description demo config and documented looping-agent parameters also validate.
Application suites were not repeated for these documentation-only edits.

## Earlier audit

Reviewed 2026-11-28 against implementation commit `18fda88` on canonical `main`.
The initial audit updated documentation only. A subsequent user instruction also
generalized `q`; that implementation and its validation are recorded below.
No paid providers were rerun. The existing `creating-a-pack.md` is expanded as the
single agent-facing specification rather than creating a competing author guide.

## Scope and source of truth

The audit covers root documentation, database and counter-package READMEs, every
Markdown file under `docs/`, and all four published configuration schemas.
Original source snapshots, recorded report data and previous test counts are
retained as historical evidence. Historical design exports now clearly point to
implemented contracts; executable behavior is established by source and its
applicable tests, not by an old design class diagram.

Current code reviewed: core extensions/contracts/config/registry/codec/agents,
scheduler/models/observers; runner/recording; backend execution/recording/report
services; storage metric/state/artifact models; presentation resolution, summary
and inspection services; browser story/run/series consumers; bundled pack hooks.
The related AWS adapter chat was consulted read-only for its dated successful
Nova/GPT-OSS probes and unresolved Haiku agreement. No current provider quota,
credit eligibility, full live acceptance or z440 latency result is inferred.

## Review 1: ownership, interfaces and current status

- Inventory required versus optional hooks: all 15 public plugin methods and all
  eight scenario protocol methods are documented, with signature, responsibility
  and omission behavior. Distinguish structural protocols from plugin inheritance.
- Separate directory and backend workflows, automatic metric flattening, text
  exports, summary artifacts, snapshot-derived series and explicitly bound series.
- Specify complete UI metadata and explanation payloads, scientific eligibility,
  scope/version matching, provenance, partial results and current layout limits.
- Correct obsolete broad AWS blockers, frontend-not-implemented statements,
  PostgreSQL whole-table descriptions and ambiguous file/deployment defaults.
- Mark original specifications, phase logs and report outputs as dated evidence;
  do not rewrite old failures as passes or recompute historical research results.

## Review 2: agent usability and integration boundaries

- Checked actual signatures/fields against the guide and exercised the metadata
  example. Fixed the previous incorrect claim that decision order is plain actor
  ID order: it is the deterministic seeded permutation of sorted IDs.
- Explicitly distinguish generic `q` run/experiment dispatch from pack-owned study orchestration and backend
  UUID replay from directory-path replay. Explain installation in both runner and
  UI environments and survival across locked setup/sync.
- Document no automatic snapshot cadence, arbitrary renderer, export-to-chart
  inference, or metric-unit conversion. The explanation dictionary is a current
  frontend convention, not a fully validated response model.
- Describe exact series encoding, empty/unsupported/corrupt cases, complete
  comparative fields, single-run inputs and scalar-card replacement semantics.
- Require missingness, invalid versions/scopes, privacy, deterministic replay,
  bounded reads and actual stored-run UI tests in new-pack handoffs.

## Validation

- `python -m pytest tests/test_presentation.py tests/core/test_extensions.py tests/test_story.py -q`:
  **75 passed in 10.48 seconds** using the checkout's `.venv/Scripts/python.exe`.
- Introspection: all 15 public `ScenarioPlugin` methods, eight `ScenarioProtocol`
  methods and all fields of Description/MetricDescription/ScenarioPresentation
  appear in the authoring references.
- Authoring Python snippets parse; JSON snippets parse; the minimal metadata
  method executes and validates with actual Pydantic models.
- Published run/market/E1 JSON schemas exactly match `model_json_schema()`; no
  regeneration was needed.
- Repository-relative Markdown links are checked across all 59 Markdown files: 286 links, none missing.
  External URLs are retained source references, not revalidated remote resources.
- No migration, credential or recorded-result changes. Runtime changes are limited
  to the separately requested framework command and progress wiring. The existing
  untracked UI mockup is preserved outside this documentation change.

## Framework command follow-up

`q` now dispatches framework run configurations, strict paired-experiment envelopes,
and optional pack-owned studies through the selected plugin. No domain imports or
scenario-name branches exist in the dispatcher. Existing E1 study files remain
compatible through `ScenarioPlugin.run_study`; other packs need no custom hook for
normal runs or experiments. Plain logging remains default, with `--live` optional.
The README now presents the architecture diagram and core concepts first.

Two command reviews checked validation before storage creation, relative base paths,
unknown-workflow rejection, environment precedence, optional hook compatibility,
exit statuses, and domain independence. Integration tests execute and replay toy,
market, and an independently installed counter pack; an experiment covers two seeds
and both toy conditions. No paid provider calls or remote-backend acceptance rerun
are claimed for this change.

Final verification: Ruff passed; mypy passed for 105 source files;
`python -m pytest tests/test_config_cli.py tests/test_live_cli.py tests/test_progress.py tests/test_architecture.py tests/core/test_extensions.py tests/test_presentation.py tests/test_story.py --basetemp=data/test-framework-q-final --junitxml=data/framework-q-final.xml -q`
passed **100 tests in 44.12 seconds**. The earlier focused gate passed 24 tests.
An initial attempt encountered sandbox temporary-directory fixture errors; using an
explicit workspace `--basetemp` resolved them. The launcher help also passed with `uv --cache-dir data/uv-command-cache run --offline --no-sync q --help`; the default sandbox UV cache was unwritable. The new experiment JSON schema is
generated from `ExperimentConfig`; the three existing schemas remain current.

## Audited document inventory

Documents without a substantive change were checked and retained. Scope-specific
source links and dated evidence take precedence over a global rolling test count.

| Document | Treatment |
|---|---|
| `README.md` | Current contract, operation, status, links or reference consistency reviewed |
| `AGENTS.md` | Retained canonical workspace/main instructions |
| `db/README.md` | Current contract, operation, status, links or reference consistency reviewed |
| `examples/counter-pack/README.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/specs/contracts/agent-api.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/bedrock.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/config-reference.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/specs/contracts/creating-a-pack.md` | Expanded agent-facing contract; two reviews and executable/introspection checks |
| `docs/decisions.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/documentation-review.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/e1-bedrock-validation.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/e1-implementation.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/e1-live-performance.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/e1-openrouter-validation.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/end-to-end-tests.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/engine-integration.md` | Phase evidence retained; later-current references added |
| `docs/file-store-performance.md` | Phase evidence retained; later-current references added |
| `docs/framework-acceptance.md` | Phase evidence retained; later-current references added |
| `docs/framework-extension-refactor.md` | Phase evidence retained; later-current references added |
| `docs/implementation-map.md` | Phase evidence retained; later-current references added |
| `docs/specs/plans/implementation-plan.md` | Original design/planning text retained; current-contract notice added |
| `docs/information-spaces-progress.md` | Phase evidence retained; later-current references added |
| `docs/information-spaces-review.md` | Phase evidence retained; later-current references added |
| `docs/specs/contracts/information-spaces.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/interpretable-ui-progress.md` | Phase evidence retained; later-current references added |
| `docs/linux-setup.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/market-agents.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/specs/design/market-spec.md` | Original design/planning text retained; current-contract notice added |
| `docs/mockups/README.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/model-errors.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/specs/plans/next-steps-plan.md` | Original design/planning text retained; current-contract notice added |
| `docs/progress.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/project-bug-sweeps.md` | Phase evidence retained; later-current references added |
| `docs/raw-recording.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/README-final-draft.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/README.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/reports/e1-e2e-results.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/engine-storage-e1-results.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/m10-fake-report.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/m11-full-diagnostics.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/m7-full-diagnostics.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/m7-margin-diagnostics.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/m7-sensitivity.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/m9-scripted-report.md` | Recorded report data retained; historical-evidence notice added |
| `docs/reports/three-sweeps-market-diagnostics.md` | Recorded report data retained; historical-evidence notice added |
| `docs/repository-location.md` | Retained canonical workspace/main instructions |
| `docs/specs/plans/roadmap.md` | Original design/planning text retained; current-contract notice added |
| `docs/specs/contracts/scenario-presentation.md` | Expanded agent-facing contract; two reviews and executable/introspection checks |
| `docs/specs/design/storage-design.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/storage-implementation.md` | Phase evidence retained; later-current references added |
| `docs/storage-usage.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/specs/design/technical-design.md` | Original design/planning text retained; current-contract notice added |
| `docs/three-bug-sweeps.md` | Phase evidence retained; later-current references added |
| `docs/traceability.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/two-more-bug-sweeps.md` | Phase evidence retained; later-current references added |
| `docs/ui-design-review.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/ui-implementation.md` | Phase evidence retained; later-current references added |
| `docs/ui-usage.md` | Current contract, operation, status, links or reference consistency reviewed |
| `docs/specs/design/ui.md` | Current contract, operation, status, links or reference consistency reviewed |

Configuration schema inventory: `docs/schemas/run.schema.json`, `market.schema.json`, `e1.schema.json`; all current. Added `experiment.schema.json` for the framework envelope.


## Market runtime readiness — December 8, 2026

Updated both five-model negotiation and the stronger paced Bedrock study, including
smoke configurations and the stronger generator. Every information space has a
user-authored description and advertised claims. Each study has two isolated
pair communication rooms. Model actors use bounded framework loops; the stronger
heuristic control remains deterministic. The historical negotiation condition
study now references the preserved single-call base.

Two bug sweeps covered configuration/model budgets and then runtime limits,
permission isolation, intermediate calls and replay. They found and resolved
misplaced prompt routing instructions, deterministic-arm preflight rejection and
a duplicate YAML key during configuration rewriting. Final combined regression:
77 tests passed. Mypy passed 189 source files and Ruff passed. No paid provider
calls were made; installed dependencies and credential presence were checked
without exposing values. Provider access and live behavior require the smoke.

Four browser checks passed (three runtime cases plus space descriptions).
Browser checks exercise recording/replay and the production UI with generic,
negotiation and stronger-study configurations, on desktop and mobile. The
stronger test's actor selector was tightened to distinguish trader_1/trader_10.
Screenshots and test XML are under ignored `data/agent-runtime` and
`data/market-runtime-*.xml`. Descriptions and advertised claims are checked in
communication details alongside system prompts and intermediate tool history.
