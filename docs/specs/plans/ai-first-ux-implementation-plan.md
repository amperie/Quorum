# Quorum AI-first UX refactor — phased execution plan

**Status: implemented in stages on the dedicated branch; release acceptance remains open.** The owner authorized implementation of every phase on this branch. This is the execution plan for the [comprehensive UX and scenario-pack proposal](../proposals/ai-first-ux-refactor.md). See the [execution ledger](../../reports/ai-first-ux-refactor-progress.md) and [continuation/final-sweep evidence](../../reports/ai-first-ux-continuation.md) for actual gate results, defects, independent reviews, tested and unverified paths. A checked scoped task does not waive the full release gate.

**Dedicated branch:** `refactor/ai-first-ux` from `main` at `c1c16159b2e6ea62686a4d6f78a51aae0d3494a6`. All refactor code, tests, documentation and interim acceptance commits go here. Do not merge into, push changes to, or deploy from main until explicit owner approval after final acceptance. The repository's normal main-only rule remains in effect for other work. Use the canonical checkout in [AGENTS.md](../../../AGENTS.md); never discard or move unrelated uncommitted changes. If the canonical checkout is dirty or in use, coordinate before switching; do not stash or reset someone else's changes. No additional feature branches or worktrees without authorization.

**Scope:** Quorum only. No shared UI library, schema, services, dependency or release coupling with Researcher, NURESA, NeuralSignal, Orbit or other systems. The framework owns generic simulation, lifecycle, storage/query, replay/recording, UI shell, component rendering and action execution. Scenario/task packs own domain logic, metrics, scientific evaluations, terminology, projections, declarative views, specialized UI components/visualizations and domain-specific guidance. The current implemented contracts remain authoritative until verified additive replacements; retain historical data, v1 entry points, existing APIs, research definitions and results. New packs must be possible without modifications to shared Quorum code.

## Non-negotiable approval conditions — research-question-first and pack ownership

All prior UX guidance consolidated in the proposal applies, not just this shorter checklist. Build a usable research application, not a schema browser. Treat any unmet requirement as a defect or explicitly unverified blocker.

### Research-question contract and traceability

- [ ] Before designing each view, document its primary user, primary question, decision or next action, expected answer/evidence, scope and comparison baseline, supporting questions, meaningful empty/partial/stale states, and how to reach the exact recorded evidence. Review this with the IA alternatives. Each top-level section, chart, metric, table and action must trace to an approved question; remove unsupported or repetitive items. The screen is not a copy of the database/API payload.
- [ ] Pack authors provide question definitions and priorities, domain terminology, human-readable interpretations, comparison rules, semantic model bindings, presentation composition, domain actions and their scientific limits. The host supplies consistent navigation, responsive layout, disclosure, accessibility and evidence routing. Specify exact field and validation semantics in Phase 1, rather than inventing a new unreviewed metadata format here.
- [ ] Show the answer or status first, then the reason and comparison, then supporting evidence, then raw detail only on demand. No raw field names, giant object viewers, unexplained metrics, speculative conclusions, default log walls or dashboard filler. Distinguish unavailable/unrecorded from zero; show units, direction, conditions, scope and uncertainty. A pack can add an essential specialized visualization only when it answers an approved question better than existing components.
- [ ] Add a question-to-view-to-model-to-oracle-to-browser-test traceability matrix in the dated phase ledger. Include generic questions (What ran? What changed? What evidence supports this? What did this actor actually see?) and at least one distinct high-value scientific question per available scenario/task. E.g., market: how did treatment affect execution, outcome and allocative efficiency versus a comparable control; scheduling: what work remains and what constraint or dependency is responsible; E1: how do control/intervention results and delivered information differ; communication: who actually received what and when. Do not infer cognition or causation from a published event. Use actual applicable recorded definitions, not invented measurements.
- [ ] For every required journey, the browser reviewer receives only a realistic task/question, not implementation details, route names, screenshots with answers or prescribed selectors. Assess unaided first choice, discovery, correctness against an independent recorded oracle, time/steps, wrong turns, confidence, and evidence drill-down; apply the existing weighted rubric (85/100 minimum, no dimension below 3) and functional/scientific/accessibility blockers. Record failure and fix, not just "page rendered".

### Framework vs scenario/task pack boundary

| Framework only | Scenario/task pack only |
|---|---|
| Engine, scheduler, runtime, discovery, lifecycle, storage/index/query, permissions, bounded evidence access, publication/replay/branch, generic command handling | Domain rules, simulation configuration, domain state and actions, actor perspectives, scoring, scientific metrics/calculations and comparisons, domain-specific diagnostics |
| Versioned semantic schemas, validation/compiler/registry, common design tokens, generic primitives, responsive and accessible layout, routes, generic interactions and shared evidence inspector | Research-question priority, domain labels/definitions, pure presentation projections, semantic UI composition, applicable charts/filters and domain-specific user workflows, specialized components/visualizations |
| Trusted component discovery/registration and safe invocation through a public typed interface, no scenario identity branches | Declarative components using stock semantic primitives by default; when genuinely necessary a reviewed, namespaced pack-owned component/visualizer using the approved SDK and typed bounded data, fallback and test fixtures |

A scenario-specific renderer belongs to the pack, not a new shared framework class or `if scenario == ...`. A truly general primitive useful independent of a domain may enter the framework only through the approved capability process. A pack may never inject arbitrary executable code from presentation data, raw HTML/CSS/JS, modify routes, query private stores, invent metrics, or bypass the registry. Any specialized frontend module uses reviewed trusted build-time registration through the existing pack capability discovery/composition boundary, host design tokens and validated typed inputs/actions; fail closed with an honest accessible fallback. Keep custom modules and their schemas/fixtures within the pack's ownership and avoid editing generic framework source to register a new ordinary pack. Declarative levels remain the default; no parallel plugin system.

- [ ] Enforce dependency direction with executable static import/AST and registry tests across core, services, API, shared frontend and packs; prohibit scenario identifiers, domain fields, calculations and bespoke renderer dispatch in generic code. Allow only explicit narrow discovery/composition and temporary legacy adapter exceptions with dated removal plan. Include intentional failing examples (hardcoded scenario name, pack internal import, raw data rendering, forbidden registry capability) and valid examples. Do not confuse a textual occurrence in docs/tests with a production dependency.
- [ ] Demonstrate domain independence through at least two materially different packs and a novel AI-authored external pack. Add or rename a pack without editing shared framework files; test discovery, config/run, render, compare, scoped evidence and fallback; assert core diff unchanged. Include a native declarative case and a genuinely specialized pack-owned visualizer or realistic extension fixture through pre-approved registration. A component needing an unapproved generic grammar change triggers review rather than a one-off workaround. Prove no pack imports private framework internals or other packs' internals.
- [ ] Preserve existing scientific results, replay/recording, v1 behavior, API routes and historical archives through adapters. Aesthetic improvement never authorizes changing the experiment or regenerating unavailable evidence.

### Repeated UX review and final research-workflow acceptance

- [ ] Phase 0 baseline/IA review before layout code; actual independent visual plus task critics at Phase 2 (component/renderer), Phase 3 (shell/journeys), Phase 4 (migrated market), Phase 5 (mixed packs), Phase 6 (novel pack), Phase 7 (integrated release candidate), and again after the final full E2E test. Repeat affected passes after meaningful fixes. Record before/after real screenshots, viewport, tasks and rubric, not simply prettier snapshots. Two bug sweeps per phase remain separate from these usability reviews.
- [ ] The final Playwright E2E usability suite runs from the built UI against actual deterministic recorded runs, starting with a fresh visitor/session. Find the relevant experiment/arm/run, answer scenario-specific research questions and compare conditions, locate source evidence/metric definition, determine actual agent-visible context, recover navigation/selection and investigate a partial or failed run. Exercise desktop and narrow screens, keyboard/zoom/reflow, accessibility, slow/stale/error/retry behavior and appropriate chart alternatives. Verify answer correctness and user-level task completion, not selectors alone.
- [ ] After the final E2E suite, perform the additional holistic bug sweep (17th code/integration sweep) with an explicit usability/intuitiveness track: fresh task attempts, observed wrong turns, misleading labels, density, irrelevant panels, discoverability, inconsistent navigation, mobile/reflow and accessible interactions. Fix, regression-test, and rerun applicable final tests and both UX critics on the final candidate. No final approval just because code compiles or screenshots exist. Do not merge the branch.

## 1. Execution and quality discipline

- Use the proposal as the normative target when commissioned. Read the current [scenario presentation](../contracts/scenario-presentation.md), [pack authoring](../contracts/creating-a-pack.md), [agent API](../contracts/agent-api.md), [information spaces](../contracts/information-spaces.md) and [round metrics](../contracts/round-metrics.md) contracts, [runtime guide](../../agent-runtime.md), [UI usage](../../ui-usage.md) and [E2E guide](../../end-to-end-tests.md) before edits.
- Build only the approved phase's scope. Prefer additive adapters, incremental routes and validated fallback to the proven renderer. No big-bang replacement, unrelated cleanup, live model spending, destructive migrations, production resets, changes to historical recordings or deployment. Use deterministic fixtures and isolated test stores.
- Every phase, including Phase 0 and Phase 7, must finish **two distinct bug sweeps AFTER the phase's deliverables exist**. Sweep A examines implementation/spec/contract correctness including newly added tests; Sweep B independently challenges actual behavior, integration and adversarial edge cases. Sweep B cannot merely rerun Sweep A's checklist or report unchanged findings. Use separate reviewer context where feasible and record exactly who/what reviewed; if unavailable, distinguish distinct manual/agent passes from independent review.
- Fix confirmed issues; add regression coverage before closing; rerun affected checks and re-review changed areas in **both** dimensions if fixes could invalidate earlier findings. Do not weaken assertions, ignore failures, blanket-skip, mask substantive screenshots or claim unexecuted checks. Record baseline defects separately and resolve blocking/high issues before proceeding.
- A phase that changes user-visible UX additionally needs the proposal's two independent UX critics: a visual critic reviewing actual browser images and a task critic completing realistic tasks without hints. These are separate from the two code bug sweeps. Apply the proposal rubric, record evidence, fix defects and repeat affected reviews. No self-certified independent review.
- Commit each passed phase separately with meaningful message and evidence report; keep incremental logical commits reviewable. A phase gate is a stop/go decision, not a calendar milestone. Reconfirm branch, base, current HEAD, clean/stable test revision, worktree ownership, and no main changes at every gate. If upstream main changes, inventory conflicts and coordinate synchronization; never overwrite main or silently merge new work. Rebaseline and rerun invalidated verification after any integration.
- Keep a dated phase ledger (suggested `docs/reports/ai-first-ux-refactor-progress.md`) on this branch, with phase/status, baseline and end SHA, commands/runtime/exit codes/test counts, fixture hashes and screenshots/traces, two separate sweep reports, UX critic evidence, compatibility and performance matrix, known defects, fixes/regressions, explicit NOT VERIFIED checks, deviations, risks, rollback and approval decision. Test reports must identify the exact tested tree and environment. Raw/private/large artifacts stay outside Git in suitably ignored evidence directories.
- No phase passes with unresolved critical/high defects or failed mandatory gates. Unavailable infrastructure and low-severity deferrals are explicit risks, not passes. Owner approval required for scope expansion, changed scientific meaning, breaking compatibility, new generic capabilities outside approved catalog, rollout/default change or merges. Avoid unnecessary repeated expensive tests between phases; final full-system validation is mandatory.

## 2. Phases and required acceptance gates

### Phase 0 — Inventory, baseline and UX approval (no runtime refactor)

**Deliverables**

- [ ] Confirm base/head/branch, canonical location, worktree status and available local services; inventory packs discovered via the installed `quorum.scenarios` entry points, additional external packs, API/routes, persisted formats, optional capabilities, state/metrics/artifacts, auth and visibility, and public contract/SDK.
- [ ] Map present behavior and ownership from simulation through recording, query/projection and render. Trace all scenario-specific imports, field checks, renderer keys and assumptions in core, services, API, frontend and tests. Record evidence paths and legitimate composition-root exceptions. Inventory feature and route compatibility before replacement.
- [ ] Capture fresh baseline using existing Python, frontend, browser and E2E test harness; capture representative small/large scenarios, old recordings and critical/materialized histories with exact known metrics, screenshots, provenance, timings, console and network evidence. Pin fixture seeds, revisions, software, browser and storage environment. Establish metrics/budgets and protect existing limits; document baseline failures.
- [ ] Build task-driven information architecture for experiment, arm, run, compare, agent/space, timeline and outcome/evidence workflows. Define user questions, expected answers, semantic models, disclosure levels, actions and error/empty/loading/partial states; prototype at least three meaningful information/layout alternatives for key journeys, compare trade-offs, choose and review responsive wireframes and accessibility requirements before coding.

**Sweep A:** Cross-check inventory against code/entry-point discovery, historical contracts and actual API paths; find gaps in planned ownership, user questions, compatibility and scientific meaning.

**Sweep B:** Walk actual baseline app in browser with desktop/narrow and keyboard journeys; independently reproduce representative failures, data accuracy and performance; challenge incomplete fixtures, stale read views, missing packs and archived records. Record old defects without claiming they are newly introduced.

**Gate:** Reviewed baseline test/UX/performance evidence, complete compatibility matrix, architecture leak inventory, approved design and known blockers addressed. No risky data/production changes. Freeze baseline fixture and acceptance artifacts.

### Phase 1 — Versioned semantic contracts and legacy compatibility

**Deliverables**

- [ ] Implement strict versioned proposal envelope/model families (exact final identifiers documented), independent of scenario/schema/metric/source version, with typed intent, display data, evidence, action/reference/filter, availability/provenance and scope; explicit uncertainty/absence, units, polarity, comparison eligibility and limits. Reuse existing Pydantic contracts and distinguish illustrative proposal schema from released schema.
- [ ] Generate JSON schema and TypeScript types from one canonical source; enforce structural and semantic/relationship validation, deterministic serialization, capability negotiation and optional pack discovery through existing entry points. Add a preflight tool/fixture for valid minimal/complete and adversarial payloads.
- [ ] Add v1-to-new presentation adapters, isolated legacy renderer/metadata mapping and unknown/absent/unsupported capability fallback. Do not redefine current v1 schema or routes; avoid storage rewrites. Record v1/v2 and installed/uninstalled/historical cases in compatibility matrix.

**Sweep A:** Inspect strictness, version negotiation, identifiers, type generation/drift, reference resolution, metric semantics, privacy scope, adapter behavior and public SDK compatibility.

**Sweep B:** Exercise invalid/malformed/oversize/unknown/duplicate inputs, missing version/capability, legacy recordings, nullable and zero/negative values, stale revision and mixed versions; verify safe failure, original API equivalence and correct recorded metrics/evidence.

**Gate:** Schema/contract and negative tests pass; v1 behavior preserved, valid native and historical fixtures validate/renderable; no scientific result, persisted data or unsupported-pack behavior changes. Commit checkpoint before renderer work.

### Phase 2 — Deterministic declarative engine and component registry

**Deliverables**

- [ ] Build pure compiler/validation-to-render path, controlled semantic component registry and shared design tokens, typed binding/state lifecycle, safe action dispatcher and exact evidence links. Component selection is deterministic; packs declare intent and data rather than arbitrary JSX/CSS, scripts or queries; necessary specialized components are pack-owned and loaded through reviewed trusted build-time registration with typed data and controlled lifecycle.
- [ ] Reuse or wrap approved existing components. Implement the catalog required for approved tasks (metrics/comparisons, time series, timelines, entity/relations, tables, distributions, state facts, narrative and bounded inspection as applicable); progressive disclosure, accessible equivalents, reusable loading, error, empty, missing and unsupported states.
- [ ] Add generated-type/catalog synchronization checks, invalid renderer tests and architecture tests preventing pack-specific branching/imports in shared renderer and service logic. Define component extension approval and isolated migration exception mechanism.

**Sweep A:** Review renderer purity, allowlist and registry validation, semantics, stable identity, focus/a11y, security, no I/O during render, namespace and state ownership, no duplicated UI framework.

**Sweep B:** Render v1/native/invalid/large fixtures in the actual app, trigger actions and evidence navigation with valid/invalid scope, missing models, lazy load, long labels and narrow screens; test state reset, deterministic output, keyboard, failure/retry and isolation across scenarios.

**Gate:** Compiler and renderer tests, schema/catalog checks, existing React checks and targeted Playwright pass; controlled fallback, valid navigation and technical evidence intact; visual and task critics pass on actual fixtures.

### Phase 3 — Common application shell and human-centered UX

**Deliverables**

- [ ] Implement approved shell/navigation and consistent context: experiment → arm → run, outcome-first overview, comparisons, timeline, agents/information spaces, technical evidence. Prioritize the researcher's questions; raw data and logs are opt-in drill-down. No card salad or duplicated navigation.
- [ ] Port current startup/run/archive/branch/replay/inspection/recovery workflows and deep links using incremental integration. Unify critical-only/full/materialized views using coverage metadata and existing read APIs; keep existing queries lazy/bounded, pin revisions and exact scope. Use fallback/rollback toggle until feature parity established.
- [ ] Implement keyboard and responsive navigation, focus restoration, accessible charts/tables, status and failure/empty states, context persistence, route and selection behavior.

**Sweep A:** Review IA vs approved task map, route/action parity, read context, permission/provenance, state management, accessibility, responsive design, archive and branch semantics.

**Sweep B:** Use Playwright for full real recorded fixture journeys, including cross-run switching, old links, stale/out-of-order responses, partial and failed import, delayed data, keyboard/mobile behavior, branch/replay and error recovery. Compare baseline UI task and read/render latency.

**Gate:** All high-value tasks and old route/action behaviors demonstrated in browser; coverage distinctions and selection preserved; no unexplained performance regression; two actual-browser independent UX critic passes.

### Phase 4 — Extract scenario-specific presentation and diagnostics from framework

**Deliverables**

- [ ] Migrate market-specific presentation from shared `frontend/src/run-view.tsx`, `critical-run.tsx`, `run-summary.tsx`, `task-panels.tsx`, `analysis.tsx`, and `renderers/experiment-charts.js` into scenario capability declarations, typed projections and generic supported components. Re-inventory actual files/remaining leaks before edit.
- [ ] Move market/portfolio/efficiency-specific interpretation, labels, diagnostics, metric applicability and domain analysis guidance from generic service/API code (including identified inspection, market diagnostics, diagnostic backfill and analysis bundle paths) to owning pack/capabilities. Retain generic query, recording, scheduling/backfill orchestration, permissions, budgets and existing route wrappers. Do not move simulation truth into rendering.
- [ ] Compare old/new on existing deterministic market fixtures including portfolio/demand/multi-asset, absent metrics and archived/critical runs; legacy output compatibility and exact scientific calculations remain unchanged. Add failing architecture examples for forbidden imports, field-name assumptions and unapproved pack-specific views.

**Sweep A:** Trace boundary ownership from pack to API and UI, domain calculations, provenance, rounding/scope and compatibility wrappers; examine all shared domain dependencies and exceptions.

**Sweep B:** Run recorded market variants through simulation/record/replay/API/UI, compare actual stored metric/accounting values against independent or existing reference assertions, exercise absent capabilities and unrelated pack rendering and performance. Check no accidental backfill or data mutations.

**Gate:** Shared shell/services free of scenario specialization other than documented isolated compatibility/composition mechanisms; market behavior, existing endpoints and artifacts equivalent; other scenarios pass; UX critics confirm migrated views meet real tasks.

### Phase 5 — Remaining scenario/task packs and migration

**Deliverables**

- [ ] Exercise E1, communication, toy transfer, cooperative orchestration, cooperative scheduling and cooperative coding as present in the actual entry-point inventory. Verify nested pack delegation, task-specific views, metric identity, paired comparisons and information-space/actor perspective semantics. Adapt necessary pack-owned metadata/projections, not scientific algorithms.
- [ ] Provide optional migration walkthrough for existing packs: inventory legacy hooks/metadata → validate native model → declare view/evidence/action intent → test v1 fallback and historical data → compare native output → release separately. Existing packs need not all be rebuilt; adapter support is mandatory, native migration optional where legacy rendering suffices.
- [ ] Demonstrate v1/native/unknown/uninstalled/failed/partial variants and external pack path where available. Document per-pack capabilities and exactly what was tested for both publication paths and storage backends; never assume external packs discovered or migrated.

**Sweep A:** Audit pack boundary, optional hooks, version and migration semantics, comparison compatibility, domain-specific terms, E1 metrics, task nesting and visibility.

**Sweep B:** Run pack matrix with deterministic scripted/fake runs, recording/replay/ingestion, switching packs on actual UI, compare compatible and incompatible metrics, inspect specific actor-visible evidence vs world state and event time, test historical artifacts and missing capabilities.

**Gate:** Every available pack is classified with supporting evidence; required current behavior and scientific reference values preserved; external or remote cases not accessible recorded NOT VERIFIED; native examples and optional migration instructions work; two UX critic passes for affected presentations.

### Phase 6 — AI extension authoring and mechanical governance

**Deliverables**

- [ ] Publish executable Quorum-only SDK and contract docs, semantic catalog/registry introspection, starter templates, IA/task/design approval forms, pack prompts, approved extension workflow and test recipes. Integrate concise mandatory instructions in AGENTS.md/CLAUDE.md without erasing existing rules; enforce schema, capability and dependency checks in actual build/CI or executable local acceptance gate.
- [ ] Include exact examples for ordinary new pack, old pack adaptation, error/fallback/evidence and controlled generic-component proposal. No arbitrary custom frontend code or bypass; specialized scenario components stay in their owning packs behind reviewed registration; only genuinely generic new component/contract changes use the framework capability proposal.
- [ ] Perform a clean-room AI exercise with a novel deterministic scenario, using only published pack instructions/SDK and templates. Do not permit writes to framework services or shared frontend during exercise. Install/discover, run, record, replay, compare, render and validate evidence/invalid inputs. Repair docs/contracts/necessary generic issues in a separate approved core change, then repeat clean-room exercise without extra undocumented hints. Record actual diff and reviewer independence.

**Sweep A:** Review completeness of contracts, prompts/templates and lint/build enforcement; identify accidental hidden assumptions, loopholes, duplicate registries and undocumented behavior; prove enforcement with intentionally invalid fixtures.

**Sweep B:** Challenge the toolkit through the clean-room exercise and adversarial pack payloads; test compatibility, discovery/uninstall/fallback and representative browser flows. Verify core code untouched by ordinary extension and compare declared UI with actual evidence.

**Gate:** Novel pack can be built without framework changes by an AI author; all guardrails tested, real contracts self-contained, actual browser evidence and UX reviews. If independent clean-room AI context is unavailable, do not claim this gate passed.

### Phase 7 — Integrated candidate, migration and rollback preparation

**Deliverables**

- [ ] Integrate all phases on the dedicated branch, reconcile old/new rendering coexistence, archive coverage and performance budgets; verify feature/route/API/SDK parity, install/build packaging, dependencies, schema generation, operational migration and rollback docs. Record how to restore the old shell without data rewrite; test fallback and re-enable on disposable fixtures.
- [ ] Exercise cross-feature integration matrix on candidate and review accessibility, actual screenshot differences, task completion, long/high-cardinality datasets, partial/failed state, resource lifecycle and performance baseline. Prepare dated final test inventory and fresh isolated artifact directories.
- [ ] Reconcile implemented contracts and doc status accurately. Keep deferred/out-of-scope limitations explicit. No automatic switch in production, new default affecting operators, or merge.

**Sweep A:** Cross-layer review of entire candidate, architecture exceptions, migration safety, source/version/visibility and consistency of documented interfaces, rollout/fallback and tests.

**Sweep B:** Integrated adversarial smoke through actual built app, legacy and native data, scenario switches, recovery, archive, concurrency, access and rollback; pressure-test performance and browser behaviors. Two UX critics review candidate.

**Gate:** Candidate ready for locked final validation, all eight phase gates and sixteen distinct bug sweeps recorded, no unresolved blocking/high failures, UX reviewers' conclusions documented, repository clean for exact-candidate test runs. This does not yet constitute final acceptance.

## 3. Final validation — after all eight phases and their sixteen bug sweeps

This is an additional end-to-end cycle, not a substitute for a phase gate.

### Final gate A — Full end-to-end test run

- [ ] Freeze candidate SHA and source/runtime fingerprints, record environment, browser and dependencies, full fixture and backend matrix, and command/output locations. Use fresh output directories and disposable configured test stores. No live model keys, paid calls or production mutation.
- [ ] Execute the complete existing Python regression suite INCLUDING all end-to-end suites, architecture, core/pack/service/storage/record/replay and browser tests; run frontend build, checks and Vitest, schema generation validation and all new tests. Use current repo scripts; commands below are a verified starting recipe at the branch base, adjust and record any changes.
- [ ] Validate actual functional journeys from config/pack discovery through simulation, recording, materialization/query, UI and actions/branch/replay. Cover every available pack, v1/native/missing/unknown variants; critical-only/full/materialized and historical records, file storage and PostgreSQL/MinIO where available; ensure permissions, exact metrics, evidence scope, provenance, source identity, old deep links, and rollback. Use fixture-driven cross-scenario tests, not just component mocks.
- [ ] Execute real Playwright on the built app, including desktop/tablet/mobile, zoom/reflow, keyboard-only, accessibility scan plus manual checks, screenshot/traces, long/large/partial/stale/error/empty states, concurrency/order, retries and network/console checks. Run independent final visual and task critics against the candidate and apply the rubric. Measure comparable baseline/final latency, requests/bytes, rendering, memory, chart and evidence budgets; fix substantive regressions.

Reference commands (run from the canonical checkout; choose a new unused E2E path each time, install documented extras/services and browser where needed):

~~~sh
cd frontend
npm ci
npm run check
npm test
npm run build
npm run test:browser-assets
cd ..
uv run --locked ruff check .
uv run --locked mypy src/quorum
# Run the regression and full E2E layers separately to retain timing/evidence.
uv run --locked pytest -q tests --ignore=tests/e2e
uv run --locked pytest -q -s tests/e2e --e2e-output runs/e2e-ux-final-initial
~~~

Run the frontend install/build/browser assets before Python checks that depend on them; preserve the actual harness setup. The separate two pytest commands together must cover the full pytest inventory; do not omit E2E, browser or new tests. Explicitly execute any E2E suites outside `tests/e2e` as part of the regression layer; if the harness changes, inventory test collection and prove equivalent coverage. Refer to [end-to-end-test guide](../../end-to-end-tests.md) and [performance implementation](../../performance-implementation.md) for output and service setup; record backend-specific commands and skips. Existing E1 long offline suite is expensive: budget time for it, do not replace with golden shortcuts. New tests should reflect each phase's contract and browser gate, not just rename previous suites.

### Final gate B — Additional end-to-end bug sweep

- [ ] **Perform after Final Gate A**, on the tested candidate and evidence. This is the seventeenth bug sweep, separate from all sixteen phase-level sweeps and distinct from the test execution itself.
- [ ] Perform a fresh holistic trace from every pack's simulation and metrics through recording/replay, read/API contract, adapters and registry, route and UI evidence/action. Review aggregate diffs against base and all phase findings. Seek failures crossing previously audited boundaries (mixed schema versions, stale/duplicated IDs, wrong or inaccessible evidence, archive coverage, permissions, cached revision, inconsistent metrics, deleted/unavailable runs, retry/race conditions, resource leakage, browser focus/reflow, regression under scale, rollback and installation).
- [ ] Reproduce suspected defects using real recorded fixtures and adverse timing, malformed/missing data, network/backend errors and actual Playwright. Independently check a representative set of scientific quantities using authoritative recorded data/reference calculations; compare baseline and candidate, including historical deep links and pack isolation. Do not infer agent exposure from publication.
- [ ] Fix all confirmed critical/high defects before acceptance and add regression tests; review fixes and rerun relevant affected checks. If any code, test, relevant config/data fixture or dependency changes, rerun **all final end-to-end acceptance suites and relevant regression/browser/a11y/performance checks on the final SHA**, with new evidence directories; repeat sweep coverage for fixed boundaries. If no changes, exact tested SHA and unchanged environment are necessary to reuse Gate A results. Do not declare green using evidence from an obsolete tree.

### Final gate C — Acceptance and handoff

- [ ] Provide a dated consolidated report: baseline/final SHA, phase commits, all sixteen sweep outcomes and the additional final E2E sweep, tests/commands/exit status and failures/fixes/retests, screenshots/traces, independent UX rubric/critic findings, compatibility matrix, performance comparison, clean-room pack exercise and diff, migration/rollback, risk register and NOT VERIFIED cases. Demonstrate final source revision is the one tested.
- [ ] Explicitly check all original proposal acceptance items, not only the roadmap boxes. Mandatory failed/unverified checks block release unless owner explicitly accepts a documented exception; never label exceptions as passes.
- [ ] Verify all refactor commits are on the dedicated branch, working tree status is understood and no unrelated files or main updates were made. Push branch, provide commit and compare links, status report and recommendation. Leave it unmerged. Owner separately approves any merge, production rollout or old-contract retirement.

## 4. Implementation kickoff prompt

When ready, instruct the coding agent:

> Implement the Quorum AI-first UX refactor on the existing `refactor/ai-first-ux` branch only. Read this execution plan, its linked UX proposal and current repository instructions/contracts in full. Do not merge or push refactor changes to main, use another repository, share code with Researcher, or change simulation science, history or existing interfaces. Work through phases 0–7 sequentially, including the design gate, contract compatibility, approved renderer and shell, scenario-pack extraction/migration and AI guardrails. After EACH phase independently perform Sweep A (static correctness/contracts) and Sweep B (dynamic/adversarial integration), fix defects and add regression tests; separately perform two actual-browser independent UX critic passes for applicable phases. Enforce all non-negotiable research-question-first and pack-ownership approval conditions: document question-to-view-to-oracle-to-browser-test mapping, keep domain-specific UI components and visualizations inside scenario/task packs, statically and dynamically enforce the boundary, perform repeated actual-browser UX reviews and final unaided research-question E2E usability tasks. Record gates, commits, test evidence, risks and unverified checks; stop on blockers. At the end complete Final Gate A (full E2E and all regression/UX/performance checks), then Final Gate B (additional fresh holistic end-to-end bug sweep), fix and rerun the final acceptance suite if anything relevant changes, then Final Gate C (final report and branch-only push, unmerged). Do not skip tests, alter historical data, use paid/live providers, deploy or claim results not actually verified. Ask before any breaking change or release. The target is a new AI-authored scenario pack that can provide all domain-specific simulation and presentation through validated public contracts with zero ordinary modifications to the generic framework.

