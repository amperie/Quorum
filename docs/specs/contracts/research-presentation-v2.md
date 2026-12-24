# Research presentation v2: implemented authoring contract

**Status: implemented additive contract; branch-only acceptance evidence, not release approval.** The complete [AI-first UX proposal](../proposals/ai-first-ux-refactor.md), [phased plan](../plans/ai-first-ux-implementation-plan.md), and [test ledger](../../reports/ai-first-ux-refactor-progress.md) govern all AI-generated extensions. This document describes the subset actually implemented. The two documented independent external pack installations passed their scoped checks. Do not claim that future semantic families, accessibility certification or final release acceptance have been delivered.

## Non-negotiable ownership rules

| Framework owns | Scenario/task pack owns |
|---|---|
| Navigation, tabs, layout, responsive design, accessibility primitives, selection lifecycle, loading/error/empty states, authorization, read boundaries, generic semantic components, registry and rendering | Research questions, metric definitions and applicability, evidence interpretation, scientific calculations and simulation, priority, units and precision, conditions, visualization choice and placement, scenario-specific component implementation |

Never make a shared component branch on a scenario name, metric key, domain field or plugin-specific JSON shape. Never add a new generic service just for a scenario. Never expose arbitrary script, SQL, HTML, imports, CSS or executable expressions through a declaration. No new theme, independent router, shell, bespoke table/card system, generic catch-all JSON dashboard or direct persistence access. A need that genuinely applies to multiple domains is a proposed framework capability with versioned contract and independent review, not a new escape hatch.

## Before code: design approval template

Complete for each user journey and scenario version:

| Field | Required answer |
|---|---|
| Research question | One question with a decision or outcome a researcher needs to understand |
| User audience / intent | Researcher task, hypothesis, comparison or inspection; not a backend entity |
| Primary answer | One result, exact metric or evidence reference, scope, unit and missing/uncertainty semantics |
| Supporting context | Up to four explanatory measurements; no repeated totals |
| Interpretation limits | What this run does **not** establish; treatment effects require valid paired comparisons |
| Visualization | Existing approved component and reason chosen for this question; table/text equivalent |
| Disclosure | Default answer, next-level context, opt-in exact raw evidence |
| Actions | User intention, selection/read boundary, success/error/empty state, keyboard and mobile path |
| Oracle | Independent known fixture or persisted evidence and formula; no self-confirming UI test |
| Acceptance | Reviewer tasks, screenshot routes and breakpoints, measurable completion criteria |

Compare at least two candidate layouts; prefer the least complex one. Decline any unsupported scientific conclusion. Reviewer approval is separate from author approval, not a screenshot-only checkbox. Follow the full proposal rubric and two bug sweeps per approved phase.

## Current SDK and wire behavior

- Python `quorum.core.research_presentation`: `ViewDefinition`, `ResearchView`, `MetricModel`, `Section`, `EvidenceReference`, `UiCapabilities`, `PanelSlot`, `RegisteredView`. Strict frozen Pydantic, bounded lengths, no extra fields. JSON schema and TS types are generated, not manually edited: `uv run --locked python scripts/generate_research_presentation.py` and `--check`.
- The existing `ScenarioPlugin.presentation()` remains the authoritative v1 metadata/catalog. `research_view(config: dict) -> ViewDefinition | None` is optional and pure; use declared, applicable v1 metric keys, not raw field paths. Choose one primary and at most four distinct context keys; other measurements automatically move to **All other measurements**. Metric-less v1 artifact stories retain their existing UX.
- Framework `StoryService.summary()` builds `research_views` from verified persisted outcomes only. Version, scope, configuration and uniqueness are checked by the existing v1 projection before adaptation. The host binds run ID and decimal-string revision and creates metric evidence references. It never computes a scientific metric from a presentation. A missing measurement is null with an explicit reason, never zero. Zero and negative values are valid. A v1 `boolean` unit explicitly records 0 or 1; rendered as No/Yes, original evidence unchanged. The component does not guess boolean from a metric name. Large exact integer wire values beyond JS safe range currently fall back to v1; extended exact numeric support remains a required contract improvement.
- `ui_capabilities(config)` optionally declares slots for known v1 panels, and typed keys for run/experiment custom views. Experiment configuration wraps `base_config`; do not assume a run config or ignore arm-specific overrides. Only reviewed installed components may implement a registry key. Existing capabilities with no declaration are supported via v1. Unknown panel keys, duplicate slots, bad refs and stale views fail closed; missing renderers show a bounded unavailable state.
- `POST /api/v1/experiment-summary` retains v1, adds `data.research_views[run_id]`. `GET /api/v1/experiments/{id}/presentation-capabilities` resolves the installed scenario/version. Actual browser compiler validates structural/schema and relationship constraints; no eval. ReadView revision stays a decimal string over HTTP; do not convert counters to JS floats. The primary and context metrics use the same immutable read boundary; evidence queries lazily resolve exact metric ID plus definition.

### Minimal native pack change

```python
from quorum.core.research_presentation import ViewDefinition

# Inside the installed ScenarioPlugin implementation, alongside presentation().
def research_view(self, config):
    return ViewDefinition(
        question="Did the process complete and what resources remained?",
        primary_metric="completed_items",
        context_metrics=("remaining_items", "elapsed_seconds"),
        limitations=("One observed run does not establish a causal effect.",),
    )
```

Declare those exact metrics with `MetricDescription` in the pack's existing `presentation()`; they must be recorded and uniquely verified by the same v1 metric definition. Do not manufacture a measurement in this hook. If no valid primary can be defined for a configuration, return `None` for legacy behavior rather than picking a raw numeric field.

### Specialized components

1. First use the semantic metric renderer or existing approved v1 structured panel. Declare compatible panel placement only for existing `PanelDescription.key` (`timeline`, `results`, `hidden`). Hidden does not delete recorded evidence.
2. For a genuinely scenario-specific visualization, implement the component under `frontend/src/packs/<owning-pack>/`. Register via that directory's `ui.ts` exporting `renderers: PackRenderers` (`summaries`, `runs`, `experiments`). Use namespaced keys for new components (`my_pack.analysis`); historic renderer identities such as `market-ownership-v1` are compatibility only.
3. Declare the same key and user-readable label via `UiCapabilities` and `RegisteredView`. The reviewed Vite build-time glob discovers the modules. Strict keys and duplicate detection prevent load-order overrides. No runtime remote module loading. Registering a new renderer is a code change requiring an independent UI/architecture review, not an arbitrary declaration feature. Reuse framework Status and request primitives, preserve run view, scope and errors. Do not query provider, alter simulation or reconstruct missing evidence on UI reads.
4. Existing `/diagnostics` endpoints are **legacy compatibility only**; they route via `ScenarioDiagnostics` to a bounded pack reader. Market implementation and offline backfill are under the market pack; the two legacy service filenames simply forward. Do not create new bespoke routes via this legacy interface. New generic bounded panel/evidence capabilities should use approved contracts. The legacy reader still depends on existing explorer/storage public interfaces and legacy query shape; a narrower SDK is outstanding.
5. Do not use pack CSS to alter unrelated views. Components must include labeled chart/table alternatives, keyboard interaction, focus states, explicit scope, no color-only meaning, mobile layout and no page-level horizontal overflow.

## Existing pack migration decision

No wholesale rewrite is required. The v1 `presentation`, metric definitions, `explain`, `event_summary`, `state_facts`, artifact and panel contracts remain. Migrate one research question at a time: inventory existing authoritative artifacts and applicability; write the question/oracle table; declare priorities for each configuration; if necessary register pack-owned custom visualization; compare native vs v1 exact measurements including missingness; verify native and fallback, old links, partial/failed, archived/full/materialized views and scope; record tests; independently critique and approve. Never rewrite historical results or rerun models to repair UI. Existing replay fingerprint enforcement remains intact: code changes can require an explicit historical migration; do not bypass or pretend old tapes were replayed.

| Pack | Current status |
|---|---|
| market | Native market/private-value, portfolio and demand question policies; legacy summary/diagnostics and timeline panel registration. Validate each config and arm, not just one market fixture. |
| toy_transfer | Native transfer count, balances and rejected attempts; verified deterministic browser task. |
| cooperative | Native success/constraint/schedule/time/evaluation priority. Actual pack matrix acceptance still pending. |
| cooperative_scheduling and cooperative_coding | Task providers now supply their own research questions and priorities; the shared runtime owns workflow evaluation and communication presentation. Scheduling uses recorded constraint failures and completion time; coding uses recorded test verification. |
| e1 | Existing artifact-only paired narrative stays v1; do not replace with an invented numeric summary. Native comparison contract pending. |
| communication | Native correct-answer and submitted-answer boolean outcomes for new recordings. Historical files lacking scalar results remain explicitly unavailable; inspect the recorded evidence without inferring receipt or causation. |
| unknown/uninstalled | Existing compatibility and bounded fallback; no scenario inference. First external clean-room installation, recording, replay, browser and uninstalled fallback verified. Remote verification outstanding. |

## AI coding and critique instructions

**Author:** Read `AGENTS.md`, this contract and the complete proposal/plan. Modify only your owning pack unless an approved generic capability is necessary. Deliver the design table, explicit declarations and independent recorded oracles. Use generated contracts and no undocumented field paths. Add tests for valid, zero, missing, incompatible, cross-run, partial, stale, and malformed inputs. Do not mark your own UX approval.

**Critic A (task/IA):** Work in a fresh review context. Start from the research question and actual built browser, not the author's rationale. Time the task from discovery to understanding and evidence. Identify misleading inference, hierarchy problems, poor labels, repeated data, unnecessary controls and dead ends. Compare actual answer to the oracle and rate each rubric dimension. Report severity and evidence.

**Critic B (accessibility/interaction):** Independently use keyboard only, mobile 390×844 and desktop 1440×900; inspect focus, labels, reading order, disclosure, chart alternatives, screen-reader roles, errors and stale/partial/empty handling. Stress long text, dense data and repeated run switching. Report tasks and screenshots; do not sign off from compilation or author's screenshots alone.

## Executable checks and Playwright review

1. `uv sync --locked --extra web --extra postgres`; `cd frontend && npm ci`; install the Playwright Chromium version with `uv run playwright install chromium` from repo root. Use a disposable store, no live model calls, no production data. If browser or remote backend cannot be installed, label NOT VERIFIED.
2. `uv run python scripts/check_ux_contract.py` executes schema/architecture/contract checks, frontend type/lint/unit/build actual file-backed Playwright UX tasks and both independent external-pack exercises. This is a **minimum checkpoint**, not final acceptance. Remote test matrix, broader baseline regressions, complete phases and separate final E2E sweep remain mandatory.
3. In Playwright choose recorded run via real discovery. Read primary answer without technical inspection; verify value and context via independent fixture oracle; use keyboard to reveal other measurements and exact evidence; check no early exact evidence request; check unrelated pack does not acquire market-specific controls; switch run and reload; mobile at 390px with no page overflow; capture actual screenshots. Test hidden vs unavailable explicitly. Record failures with reproduction, severity, fix, retest and regression.
4. Repeat separate bug sweep A (static ownership, semantic/privacy/state) and B (actual behavior/adversarial). Then full end-to-end across all phases, independent critic reviews and separate end-to-end bug sweep. Do not merge to main without owner approval. Keep test commands/results and unverified cases in the ledger.


## Standalone author acceptance recipe

The ordinary extension path requires **no framework or frontend edits**. Use the registered
counter-pack example and the public Python interfaces in [creating a pack](creating-a-pack.md).
Before implementation write the independent expected values, research question, primary
and context metrics, actor-visible facts, compatibility criteria, and missing-result policy.
A numeric primary needs a scalar recorded at the final boundary. For new boolean scalar
fields use the declared `boolean` unit; the recorder publishes explicit zero/one. Never
add a raw JSON map to get around the metric model.

Create a standard Python distribution with a `quorum.scenarios` entry point, install it
into an isolated environment with Quorum, and validate before recording. In the locked
development environment an offline local distribution can be installed without altering
the shared environment:

```sh
uv pip install --offline --no-deps --python .venv/bin/python --target /tmp/quorum-pack-site /path/to/pack
export PYTHONPATH="/tmp/quorum-pack-site${PYTHONPATH:+:$PYTHONPATH}"
.venv/bin/python -m quorum validate --config /path/to/minimal.yaml --output /tmp/pack-recording
.venv/bin/python -m quorum run --config /path/to/minimal.yaml --output /tmp/pack-recording
.venv/bin/python -m quorum replay --run /tmp/pack-recording
```

For actual HTTP/UI review, use a *new* disposable directory, with no production credentials.
Save the following as `deployment.yaml` (paths are relative to the configuration file;
choose an unused loopback port):
```yaml
web:
  host: 127.0.0.1
  port: 8765
  log_file: ui.log
storage:
  backend: file
  secrets_file: .env
  file:
    root: disposable-store
```
Create a private adjacent `.env` using a random ASCII token of at least 32 characters
without whitespace (e.g. `QUORUM_EXPLORER_TOKEN` from Python's `secrets.token_hex(32)`).
Never commit that file. Keep the same pack import path for the CLI and server.
```sh
.venv/bin/python -m quorum store experiment --config /path/to/minimal.yaml --seeds 31:33 --storage-config /tmp/pack-test/deployment.yaml
.venv/bin/python -m quorum store replay --run RETURNED_RUN_UUID --storage-config /tmp/pack-test/deployment.yaml
.venv/bin/python -m quorum ui serve --config /tmp/pack-test/deployment.yaml
```
Sign in locally using **Explorer access token** and **Connect to workspace**. Choose the
experiment, open Runs, and choose the recorded condition. Assert the visible question,
answer, supporting evidence, exact recorded value and definition, and compare matched
runs. Use Timeline & decisions to inspect what each actor actually observed; a published
message does not establish receipt. Use keyboard and mobile widths 320 and 390 CSS px.
The seed range is end-exclusive (31:33 runs seeds 31 and 32).
Run axe-core (pinned by the frontend lockfile) against the built app for all reachable
states including pending, failed, raw disclosure, plots, comparison and narrow viewport.
In Playwright, evaluate the locally installed axe source with
`page.evaluate(Path("frontend/node_modules/axe-core/axe.min.js").read_text())`
before evaluating `axe.run(document, ...)`; inline script injection via
`add_script_tag` is blocked by the production CSP. Never weaken CSP for tests.
Keep independent screenshots and exact test reports. The clean-room fixture in
`tests/fixtures/cleanroom_pack/` and its real-browser test demonstrate this workflow;
the [exercise report](../../reports/ai-first-ux-cleanroom.md) lists limits and rejected cases.
A second independent author used the same published contract to implement a
[worker-queue pack](../../../tests/fixtures/cleanroom_repeat/) with a distinct
question and private observations; see its [exercise report](../../reports/ai-first-ux-cleanroom-repeat.md).

**Artifact-only experiment explanation:** v1 `explain` must consume only pinned recorded
artifacts; the pack owns interpretation and eligibility. Supply meaningful evidence notes
for every condition, a plain-language explanation of scope, missingness, measured outcome,
matching constraints and the comparison direction. Never compare mismatched seeds/windows,
incompatible definition versions, models or provenance. For a full example see the
independent fixture; do not add special-case host routes or controls. If no existing
declaration can express the question, file a generic capability proposal rather than
injecting pack HTML/JS or adding a magic field. Approval is separate from authoring.
