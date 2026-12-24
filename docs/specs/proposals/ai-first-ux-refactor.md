# TODO — AI-first declarative UX and scenario-pack boundary refactor

**Status: COMMISSIONED / PHASE 0 IN PROGRESS.** Proposed 2026-12-23; owner has now commissioned implementation of all phases on the dedicated branch. This remains the target specification, not an implemented contract or claim of test acceptance. Every box below stays open until supported by actual evidence.

**Baseline reviewed:** Quorum main at `37a93a6b2f6fe6641c03ad0185a8e0a1724fbdca` (2026-12-23), source/docs and checked-in UI screenshots. Re-inventory the actual current checkout and installed external packs before implementation. No live app, fresh test suite, deployments, or external packs were exercised in this review.

**Scope:** Quorum alone. The design principles below are self-contained. Do not create a shared library, frontend package, schema dependency, service, monorepo, plugin bridge, or synchronized release schedule with Researcher or any other project. Maintain independent code, contracts, component catalog, authoring docs, CI and release policy in this repository. Similar principles do not imply identical implementation.

**Authority:** The existing [scenario presentation contract](../contracts/scenario-presentation.md), [pack authoring contract](../contracts/creating-a-pack.md), [cooperative extensions](../contracts/cooperative-extensions.md), [round metrics](../contracts/round-metrics.md), [information spaces](../contracts/information-spaces.md), and [agent runtime](../../agent-runtime.md) remain authoritative for the current product. The proposed design becomes normative for a future refactor only when explicitly commissioned. Where this roadmap conflicts with already-implemented interfaces, preserve them through adapters; record and approve any breaking change separately. Follow [repository instructions](../../../AGENTS.md) and preserve concurrent work. The owner explicitly authorized `refactor/ai-first-ux` as the dedicated exception to main-only for this refactor; no additional branch, worktree or checkout without authorization. See the [phased execution plan](../plans/ai-first-ux-implementation-plan.md).

**Owner's mandatory acceptance clarification:** The [execution plan's non-negotiable approval conditions](../plans/ai-first-ux-implementation-plan.md#non-negotiable-approval-conditions--research-question-first-and-pack-ownership) are normative for the commissioned refactor: every UI view answers an explicit research question with evidence, not a schema; the framework owns only domain-agnostic capabilities; scenario/task packs own all scenario-specific presentation including components and visualizations. Repeated independent actual-browser visual and task reviews plus a final question-driven E2E usability test and a separate final E2E bug sweep are release blockers. All earlier design, contract, accessibility and testing guidance remains in force.

## 1. Mission

The objective is to help people understand, decide and act, not to expose everything a system stores. A UI can be technically functional and still fail if it requires users to reconstruct meaning from internal objects, ids, metrics, logs or database schemas. The application must remain coherent as independent AI agents generate many extensions over time.

Quorum owns the user experience. Scenario packs and their task extensions own domain knowledge, simulation semantics and the interpretation of their evidence. A deterministic presentation engine owns rendering. AI authors declare intent, semantics and supported interactions; they do not program a bespoke UI for each plugin. Independent critics and executable checks enforce the boundary.

The architecture is intentionally AI-first: explicit contracts, small composable abstractions, locally discoverable documentation, stable names, standard formats, constrained generation, deterministic behavior, actionable failures, reproducible fixtures and mechanically enforced boundaries. Avoid deeply nested inheritance, hidden globals, dynamic import magic, loosely typed catch-all dictionaries, undocumented naming conventions and incidental coupling. Composition over inheritance; small capability interfaces over multifunctional base classes. Do not mistake the number of abstractions, components or lines of code for quality.

Aim for 80–90% of routine scenario and task UI extensions requiring **zero custom frontend code**; measure this, do not force unsuitable data into a component just to meet the target. No human should need to edit generated plugin UI source by hand. Humans still use the product; AI-based usability evaluations are proxies, not a substitute for actual human feedback.

### Normative language

MUST/MUST NOT are merge gates; SHOULD is a default requiring a documented exception; MAY is optional. The application-specific UX brief may tighten these rules, not silently bypass them. Requirements that describe new symbols, paths, commands and APIs are implementation targets; do not claim they exist until implemented and checked. If a published contract differs from a suggestion here, preserve the published interface and document the additive solution.

## 2. Design before code: product and UX process

For every new view or major change, progress through five stages:

1. Product design: who uses this screen, what question or decision it serves, most frequent tasks, failure cost and constraints. Identify the one primary outcome.
2. Information architecture: classify each available datum as essential, contextual, advanced or diagnostic; remove redundant elements and map the user's mental model. Design navigation around goals and entities, not service or database names.
3. UX design: propose at least three materially different approaches for significant changes. Compare task steps, cognitive load, extensibility, accessibility and failure modes. Choose one with rationale. Use wireframes populated with realistic, sanitized domain data; include mobile and failure states.
4. Visual design: apply approved design tokens and component patterns; show hierarchy, spacing, typography, responsive layout and interaction states. Reference qualities of well-designed products (e.g., efficient work tracking, quantitative comparison, simple grouped settings), not their proprietary exact interfaces. Do not adopt a new design system ad hoc.
5. Implementation: consume approved specification and contracts. Test actual running software before changing defaults or declaring completion.

At each gate save the artifact, rationale, open questions, acceptance cases and decision (approved/revise/block). For delegated, routine decisions the design reviewer may approve by evidence; record assumptions and decisions. Seek owner approval for material workflow, product, behavior, compatibility or irreversible changes outside authorization. Never fabricate approval. A minor additive data mapping using an approved component can take an abbreviated path with a documented task and fixture.

### Information architecture template (required for each screen/view)

| Field | Author must specify |
| --- | --- |
| View ID and resource kind | Stable route/slot, owning application and supported entity |
| User and job-to-be-done | What the user is trying to accomplish, not the database object |
| Primary question | One sentence; what should be understandable at a glance? |
| Primary action | One dominant action if actionable; no action required for read-only evidence |
| Essential information | Human-facing labels, units, comparison and provenance |
| Contextual information | What qualifies the conclusion? |
| Advanced/diagnostic | What belongs behind disclosure, evidence inspector or export? |
| Entry/exit/navigation | Deep link, back behavior, related resources and preservation of selection |
| Data contract | Model types, required fields, stable refs, state owner and missing-data semantics |
| Failure cases | Empty/loading/stale/partial/unavailable/invalid/error and recovery |
| Responsive/a11y | Reading and focus order, mobile actions, text alternatives, keyboard |
| User acceptance | Concrete task, completion criteria and evidence expected |

Create a table per view: datum / user question / source / transform / priority / component intent / disclosure / missing behavior. Eliminate data that answers no user question; preserve it in authorized evidence access if it is diagnostically useful.

### Design principles

- Outcome first, evidence second, raw records third. A summary must retain material qualifications, uncertainty and source links. Don't replace a precise value or scientific caveat with an overconfident generated conclusion.
- Navigation is stable across scenario packs. Use consistent human terms for entities and actions. IDs, implementation class names, JSON fields, paths and timestamps without meaning are diagnostics. Use timestamps and precise identities where they matter to reproducibility.
- Progressive disclosure: the first layer communicates status, objective, meaningful result, decision and intervention; the second expands comparison, rationale and evidence; the third exposes configuration, full records, code, logs and artifacts. Preserve discoverability, deep links, browser back, keyboard operation and export. Do not hide crucial failures, prerequisites or uncertainty.
- Interpret data; aggregate only with explicit denominator, time window and method. Compare against a meaningful baseline or target; show units and direction of improvement. Do not manufacture trends or scores. Prefer a useful table to a misleading graph.
- Remove decorative number badges, redundant headings, unnecessary cards, nested borders, duplicate controls and generic dashboards that simply count records. Use information density appropriate to the task; not everything needs a card.
- Keep one dominant action per view where practical. Label actions by consequence. Provide clear defaults, advanced settings on demand, reversible operations where supported, progress and outcome, and explicit confirmation for destructive operations already supported by the application. Never convert a recommendation into an automatically executed action.
- Use established interaction patterns, restrained typography and colors, a central type/spacing/icon/token system; semantic color must have text/icon equivalents. No bespoke styles per plugin for routine content.
- Make frequent tasks short without sacrificing scientific context: orient at a glance, meaningful primary action immediately recognizable, commonly one to three interactions from the relevant starting view. Treat these as design targets, not a reason to remove necessary checks.
- Design with realistic data: long titles, thousands of observations, many scenario packs, sparse and incomplete histories, competing metrics, delayed responses and different screen widths. Avoid horizontally scrolling entire pages or forcing desktop tables onto phones.
- No misleading confidence, false success, invented explanations or inferred historical data. Show observed/derived/proposed/verified/inconclusive distinctly. Record AI-generated interpretations as such when relevant, with evidence; never require an LLM at render time.
- Maintain feature parity and a predictable mental model as the backend or component catalog evolves.

## 3. Ownership, dependency direction and scenario boundaries

Quorum already has the correct underlying model: a deterministic generic engine accepts an installed scenario pack (and optional task extension), executes an experiment/arm/run, records evidence and exposes it through read services. The objective is to complete that same separation all the way through presentation, not to rebuild the engine or create more services.

~~~text
Quorum application shell / navigation / actions
    -> generic deterministic presentation compiler & component registry
    -> validated presentation models / read-view API facade
    -> bounded generic application/evidence/analysis services
    -> scenario pack / task extension pure presentation and domain projections
    -> pinned recorded results, artifacts, events, measures, state, lineage

Simulation execution path (distinct from presentation):
config/experiment/arm -> discover installed scenario -> domain assembly
-> generic engine/runtime/scheduler/space infrastructure
-> pack state, legal actions, transition, invariant and measurement hooks
-> generic recording/store/indexing/replay/publication
~~~

Dependencies point inward to public contracts; the composition root discovers registered implementations. A presentation read is not an execution path.

| Boundary | Owns | MUST NOT |
| --- | --- | --- |
| Generic simulation engine | Clock, phases, event queue, scheduling, agent lifecycle, model/tool invocation, delivery, recording, deterministic replay and invariants infrastructure | Understand financial trading, scheduling/coding rules, private pack fields or results |
| Scenario pack | Typed configuration, domain state/rules, legal actions/events, validation and transitions, actor-specific views and visibility, domain schedules, policies and incentives, evaluation, metrics/benchmarks, recording/export schemas, scientific interpretation and comparison eligibility | Modify framework internals, own infrastructure or storage, reimplement agent/space lifecycle, make renderer depend on domain objects |
| Task extension | Task-specific inputs, evaluation, submissions, domain metrics, evidence and presentation composed through pack's public task capability (e.g. cooperation runtime) | Duplicate reusable pack lifecycle or override pack-owned namespaces/semantics |
| Application/read services | Identity, experiment/arm/episode/run, pinned views, capture/revision, lineage/branches, discovery, pagination, permissions, budgets, artifact retrieval, existing application commands | Know specific scenario names, metric keys, config fields, accounting or task rules |
| Pack presentation/projection capability | Research questions and priority, pure interpretation of pinned evidence, definitions/units/comparability, human labels, semantic view composition, filters, visualization intents, pack-owned specialized components/visualizers under trusted registration, scoped evidence references and allowed actions | Execute engine, replay, call models, query or mutate stores, read unrelated run/actor data, dictate global routes, inject arbitrary HTML/CSS/JS in data or bypass registry |
| Presentation contracts/compiler | Validate typed declarative data, normalize legacy projections, resolve model/intent/slots, deterministic layout and component selection | Decode domain state, infer scientific meaning from names, execute arbitrary expressions, query data directly or invent interpretations |
| Renderer/design system | Shared accessible primitives, tables, charts, graphs, schedule, diff, visual formatting, responsive rendering and controlled interaction events | Calculate domain/accounting or scientific comparisons, import packs, arbitrary fetch, edit stores, mutate unrelated UI state |
| Application shell | Navigation, run selection/context, filters, focus, actions, route compatibility, common run views, loading/empty/error/stale and scope labels | Branch on scenario-config fields, special-case market/cooperation/task names, allow extensions to replace global navigation |
| Diagnostics/evidence inspector | Exact observed records, source revision, file/code/log/artifact downloads using existing APIs | Default raw object dashboard, execute untrusted artifact text or arbitrary URLs/paths, conflate observer and agent perspective |

Use composition and small capability interfaces over deeper inheritance hierarchies. Keep existing `ScenarioPlugin` and `ScenarioProtocol` signatures intact, including optional hooks and defaults. The existing Python entry-point mechanism remains the canonical way to discover packs; one registry/catalog should describe capabilities rather than inventing a second independent plugin system. Add a typed presentation facet or adapter behind that interface where needed, not a new monolithic base class. Existing engine, scheduler, codec, storage and worker contracts continue to work.

Suggested separation within Quorum (responsibilities, not a mandatory directory reshuffle):

~~~text
src/quorum/
  core/                   # scenario-independent runtime and contracts
  services/               # generic, bounded read/application services
  presentation/           # semantic models, legacy normalization, registry, adapters
  packs/<domain>/         # domain rules, state, configs, agents, metrics, projections
    presentation/         # pack-specific mapping and declarative view composition
  tasks/<task>/           # task-specific extension and presentation declarations
  web/                    # generic API and established application action handlers
frontend/src/
  shell/                  # navigation, shared run/experiment lifecycle
  api/                    # typed client, cancellation, revision and pagination
  contracts/              # generated types and validated boundary
  presentation/           # compiler, model-to-component mapping and supported slots
  registry/               # registered reusable components and optional viewers
  design-system/          # tokens, primitives, accessibility
  semantic-components/    # generic reusable representations
  evidence/               # exact recorded facts, inspector, diagnostics
examples/<pack>/          # independently installable and testable author kit
~~~

Use the existing React/TypeScript/Vite frontend and Python/Pydantic contracts. Avoid a gratuitous framework rewrite, duplicate chart library, parallel UI stack, shared cross-repository code or dependency, or giant generic configuration layer. Existing imperative/SVG renderers may remain behind a narrow typed, lifecycle-controlled adapter while migrated; do not introduce shared mutable globals as the next-generation extension API. Keep boundary rules executable. Core can know an interface and composition root can register implementations; shared services/UI cannot import a particular pack just to implement routine behavior.

## 4. Declarative presentation engine — target contract

### 4.1 Three extension levels

1. **Declare** (default): pack exposes existing semantic models, domain definitions, view intents and evidence bindings. Zero custom frontend code.
2. **Compose:** pack assembles approved components into domain-specific sections/views and names applicable filters by using documented slots, priorities, and typed model references. Host owns layout, routes, responsive behavior, actions, styles and accessibility.
3. **Extend:** after demonstrating that the available semantic grammar cannot express an important research task, propose a component via the reviewed capability process. Distinguish two cases: (a) a genuinely scenario-specific view/visualization must live in the owning pack as a namespaced, trusted build-time registered renderer, discovered through the existing pack capability/composition boundary using public contracts, not shared framework source edits; (b) a domain-agnostic reusable primitive (e.g. generic schedule, graph, or matrix) may be added to the host only with explicit approval of the generic capability. Both require schema/types, bounded inputs, host tokens and controlled lifecycle/actions, accessible fallback, keyboard/text alternatives, fixtures, tests and review. Never load provider-supplied executable browser code from a recorded artifact or configuration.

Aim for 80–90% of ordinary scenario UI extensions to use levels 1–2; measure against real clean-room authoring attempts rather than force unsuitable representations. A specialized visualization may be legitimate but belongs to its pack and must use the shared registration, input validation, action and accessibility contracts. No domain-specific if/else in the shell, raw field dashboard, arbitrary JSX/HTML/JS/CSS in declarative payloads, custom chart dialect, dynamic code, or per-pack frontend fork.

### 4.2 Initial semantic catalog and deterministic defaults

| Intent | Semantic model / representation | Default treatment |
| --- | --- | --- |
| understand_objective | objective | Research question, condition, scope and success criteria |
| understand_finding | finding | Observed or proposed conclusion, caveat, uncertainty and evidence |
| compare_outcomes | metric_comparison | Numeric result, meaningful benchmark, unit, direction and comparable delta |
| compare_conditions | comparison_table / distribution | Aligned arms, runs, seeds, common measurements and uncertainty where recorded |
| compare_groups | comparison_table / distribution | Labeled descriptive groups/participants/roles with scope and values; no arm effect inferred |
| understand_composition | composition | Part/whole or signed contributions; avoid misleading shares for negatives/non-exhaustive parts |
| observe_trend | series | Typed ordered axis with units, gaps, bounds and exact-point lookup |
| explore_relationships | graph | Typed nodes/edges; labeled, bounded, text/table alternative |
| explore_matrix | matrix | Labeled axes, scale, missing data and accessible tabular alternative |
| inspect_schedule | schedule | Task/resource intervals, dependencies, common time scale and valid status |
| inspect_transfers | transfer | Source/destination/subject, quantity, status and recorded time; generic, no financial accounting |
| inspect_diff | diff | Recorded before/after version, changes, evaluation and lineage |
| track_workflow | timeline | Ordered recorded interactions, stage/phase, parent/attempt, scope and outcomes |
| inspect_decision | decision | Observations, proposals, accepted/rejected outcomes, actual action/event and model evidence |
| inspect_information_flow | information_flow | Publication, projection, routing, delay, delivery, agent view and request evidence distinguished |
| inspect_state | state_comparison | Stable semantic facts before/after or per participant, observation time and perspective |
| monitor_progress | progress | Completed/total only when denominator known; indeterminate otherwise |
| monitor_health | status | State reason, freshness, evidence availability, intervention |
| evaluate_hypothesis | hypothesis | Claim, test, evidence, validation status and limits |
| inspect_evidence | evidence_list | Exact source, human summary, link, scope and revision |
| inspect_artifacts | artifact_list | Typed preview and download via existing scoped artifact resolver |
| browse_resources | resource_list | Search, filter, pagination, selection and deep links |
| configure | form | Typed schema, defaults, units, validation and advanced disclosure |
| resolve_intervention | intervention | Problem, consequence, supported command and confirmation |
| inspect_diagnostics | diagnostics | Original records/logs/code/config on demand, not default |

These are proposed semantic identifiers, not implemented members of the current registry. Prefer extending the existing shared table, chart, state and panel renderers rather than duplicating them. Every component MUST define exact schemas, allowed options, invariants, supported states, events, accessible names/text equivalents, responsive behavior, positive/minimal/negative examples and tests. A model is data, not layout code. Select a renderer deterministically based on intent, valid model type, declared capabilities and application design policy. If there is no honest matching representation, show an available accessible table or explicit unavailable and evidence link; never invent a scientific claim. Use the existing time/reference axis rules and explicit display units (never assume percentages or dollar amounts). Trend axis may be simulation time, decision round, task interval, or another declared coordinate; do not invent samples between boundaries.

### 4.3 Versioned public contract, built on v1

Current code validates `ScenarioPresentation(schema_version=1)`, `MetricDescription`, `EventSummary`, `StateFact`, `OutcomeReport` and `PanelDescription`. Keep all these and their documented behavior. Do not silently redefine schema_version=1. Define an independently versioned proposed `quorum.presentation/2` envelope (name provisional) and additive optional capability exposed through the existing scenario discovery mechanism. It may be a new method/facet rather than change the return type of existing presentation(); specify exact signatures and version negotiation in implementation. Version presentation schemas separately from recorded scenario versions, metric-definition versions, codec/artifact versions, distribution/source fingerprints and read-view revisions. An installed current pack does not prove what historical code executed.

Proposed model families: ScenarioPresentation descriptor (capabilities/terminology), ViewSpec (user intent, slots and priorities), MetricSpec (definition/unit/direction/scope/benchmark), typed semantic data models (comparison, series, matrix, etc.), EventPresentation, StatePresentation, FindingSpec, FilterSpec, EvidenceRef, ActionSpec. Reuse current models where adequate, not renaming for its own sake. Use canonical JSON schemas with discriminated unions and generated TypeScript types, strict required fields and explicit optional fields, enum values, maximum sizes and typed reference validation. YAML may be an authoring convenience compiled to JSON; it is not a second runtime contract. No arbitrary expressions, JSONPath, templated queries, scripts or frontend imports from the pack.

Illustrative proposed envelope, using synthetic values (the numbers resemble a checked-in screenshot; these are not a newly executed result). It specifies a domain outcome, evidence and disclosure, not pixels:

~~~json
{
  "api": "quorum.presentation/2",
  "scenario": {"id": "market", "recorded_version": "1"},
  "resource": {"kind": "run", "id": "example-run", "revision": "r3"},
  "view": "overview",
  "title": "Simulation outcome",
  "state": "ready",
  "models": [
    {
      "id": "efficiency",
      "type": "metric_comparison",
      "metric_id": "market.allocative_efficiency_percent",
      "label": "Allocative efficiency",
      "value": 23.526411,
      "unit": "%",
      "format": {"kind": "decimal", "precision": 1},
      "objective": {"kind": "maximize"},
      "baseline": {"label": "Maximum feasible capture", "value": 100},
      "comparison": {"status": "comparable", "protocol_id": "welfare-v1", "scope": "full recorded run"},
      "limitations": ["Descriptive outcome of one simulation, not a treatment effect."],
      "evidence_refs": ["welfare-evidence"]
    },
    {
      "id": "surplus",
      "type": "comparison_table",
      "title": "Realized surplus by role",
      "columns": [{"id": "role", "label": "Role", "type": "text"}, {"id": "surplus", "label": "Realized surplus", "type": "number", "unit": "USD"}],
      "rows": [{"id": "buyers", "values": ["Buyers", -90.71]}, {"id": "sellers", "values": ["Sellers", 141.44]}],
      "evidence_refs": ["welfare-evidence"]
    },
    {
      "id": "support",
      "type": "evidence_list",
      "items": [{"ref": "welfare-evidence", "kind": "artifact", "label": "Recorded welfare evidence", "handle": "example-artifact-id"}]
    }
  ],
  "sections": [
    {"id": "primary-outcome", "intent": "compare_outcomes", "model_ref": "efficiency", "priority": "primary", "disclosure": "default"},
    {"id": "role-surplus", "intent": "compare_groups", "model_ref": "surplus", "priority": "context", "disclosure": "default"},
    {"id": "supporting", "intent": "inspect_evidence", "model_ref": "support", "priority": "advanced", "disclosure": "on_demand"}
  ],
  "actions": []
}
~~~

The implementation must validate exact compatible model/intent combinations (the table in this example uses compare_groups for a descriptive role comparison, not an arm effect), model/section IDs, references, resource identity, revision and supported capabilities. The framework scopes IDs by installed scenario identity/resource/view/revision, preserves actual run and artifact IDs, and verifies the read-view binding; do not trust example strings as real identifiers. Use a stable logical ID for component identity, not a positional index. Render only typed approved slots; pack priority is constrained by shell layout and evidence/critical-state rules.

A cooperative scheduling pack can declare an equally expressive composition without React changes. For example, in YAML authoring notation: run overview purpose "Did the agents produce a valid schedule?"; primary task-completion/validity model; makespan comparison with a compatible baseline; inspect_schedule using accepted recorded schedule; explore_relationships using submission lineage; inspect_evidence on demand. The framework knows none of those domain field names. A coding task can substitute task checks, iterations, recorded diff, and lineage. An information-space experiment can emphasize delivery and decision evidence.

### 4.4 Semantic data invariants

- Metric: stable namespaced identity, human label, recorded finite number or null with reason, stored/explicit display unit and format (including divisor), objective maximize/minimize/target/unknown. Target includes value/range and semantics. Explicit ratio/percentage/denominator; never double-convert. Precision is for display only. Preserve exact integers, minor units, timestamps and raw values behind evidence. Missing, pending, invalid, not applicable, unavailable, and zero are distinct. Use schema-defined missingness; no NaN/Inf, bool-as-number or implicit defaults. Existing `MetricDescription` scope_json/parameters_json/horizon_json/version checks remain.
- Comparison: baseline or explicit reason absent, protocol/config/version, arm/cohort/split/measurement window and aggregation identity, seed/pairing policy, sample size/denominator, comparable/not comparable and reason. Pack validates comparison prerequisites and computes scientific effects when appropriate. Host formats only a defined delta or deterministically computes simple arithmetic from valid comparable values, not scientific effects from unlike runs. Distinguish absolute, relative and percentage-point changes; handle zero baseline, negatives and ties. Show uncertainty, statistical test and conditions only if actually available. No causal inference from one run, different seed, shared ancestry, model mode or insufficient recorded evidence. No grouping/ranking if incompatible. Preserve `applicable_metrics` and unavailability reasons; do not infer from nonzero.
- Series/graph/matrix/schedule/transfer: stable typed keys, x-axis semantics (simulation time, decision round, recorded interval, category), units, ordered coordinates, gaps, group/participant, scope, provenance and expected range if recorded. No fake interpolation or reconstruction. Exact point refs preserve run/commit/event. Graph edge meaning, matrix axes/scale, schedule time and status, transfer evidence explicit. Zero data vs no observations distinct.
- Findings/hypotheses/decisions: evidence, statement, status (proposed, observed, supported, contradicted, inconclusive, verified where warranted), limitations, source/derivation; do not interpret model motivation as fact. Recommendation/plan vs actual execution distinct; approval state is authoritative. No LLM call at render time; if an upstream optional analysis uses AI, identify it and its supporting evidence.
- Progress/status: simulation lifecycle, recorded evidence/publication/ingestion, archive/history/materialization status and view request lifecycle are separate. Completed simulation is not complete evidence or valid experiment. Show revision/freshness, known numerator and denominator or indeterminate, blockers, failure and recovery. A partial or stale result must be qualified.
- EvidenceRef: typed existing run/event/model-call/interactions/metric/artifact/commit/branch/source reference, opaque handle, label/type, observation timestamp/phase/participant and perspective, read view/revision, availability. Do not synthesize unrecorded observations or reconstruct state in a read. Scope to the selected experiment, ancestor checkpoint, run, time and actor view as applicable; no arbitrary path, URL or cross-run fetch. A link must resolve through the existing authorized resolver.
- FilterSpec: declared dimension, label, typed values and capability, allowed scope and clear description of effect. Event filters, participant filters, time/round windows, full-run summaries, chart measurement populations, conditions and exact artifact scope are not interchangeable. A filter must never claim recalculation that did not occur. Persist user selection safely across tabs; clear incompatible filters when switching scenarios. Pack decides domain categories and dimensions, framework implements mechanics and visible scope.
- A UI displaying values from an old version must not silently reinterpret recorded scientific results with current code. Old metric and artifact definitions remain readable; compatibility must account for scenario/config/codec/source versions, not just a UI schema number.

### 4.5 Action and state contract

Actions are data describing registered application operations (e.g. branch from verified checkpoint, inspect evidence, refresh, compare, download, materialize archive, retry, delete with existing confirmation). They are not executable callbacks, arbitrary URLs or permission grants. Typed action kind, resource ref, input contract, label, eligibility/disabled reason, consequence and confirmation policy are required. Shell dispatches through existing application services, independently validates permission/operation/resource/revision/checkpoint, preserves confirmation and reports outcome. Visibility is not authorization. Pack may declare supported domain commands where the engine and public action contract already permit them; introducing new engine commands belongs to the pack and the normal scenario capability lifecycle, not the presentation read path. Never allow a chart or LLM interpretation to execute a plan automatically.

Local presentation state (tabs, filter, display settings, selection, pending requests) belongs to the UI; authoritative run/branch/job/record state belongs to the backend. Isolate by run/view/revision. Abort or ignore late responses; maintain existing pinned `ReadView`, revision checks, stale-response conflicts, authentication, protected routes, request/response limits, bounded query budgets, controlled deletion and archive/replay guarantees. Do not add unrelated deployment/auth changes or weaken existing controls. Trusted installed Python packs remain trusted code, not a security sandbox; nevertheless presentation output is inert validated data. Custom viewers use explicit trusted build registration and constrained render context, never arbitrary client network/store access.

### 4.6 Capability discovery, validation and fallback

- Explicit discovery through the installed pack entry point; additive optional presentation version/capability descriptor and supported resource view/intent/action/schema IDs. No guessing from names or reflection into internal implementation. Negotiate highest compatible declared version; keep v1 unchanged. Publish machine-readable catalog and schemas, generated types, fixture validator, offline preflight/list/describe commands/interfaces and debugging guide with exact runnable commands once implemented.
- Validate identity, read-view revision, schema and capability, required/optional values, finite/precise numeric types, closed field/enums, model/intent matching, unique stable IDs, reference integrity, allowed action and filter/slot semantics, limits. Errors identify pack, resource/view/section, JSON pointer, expected/actual and remediation without leaking sensitive data.
- Missing optional capability is valid. Unsupported/invalid new root or incompatible pack/record version falls back to original normalized v1/generic evidence; malformed optional section shows localized unavailable with reason, siblings remain usable. A missing pack, metadata, artifact or unsupported viewer must not hide the run or fabricate a finding. Keep safe artifact inspection and original exact values available. Fail closed for unsupported actions; preserve old links and old APIs.
- Version-specific output, selected views and evidence are requested lazily with bounded page/byte/point budgets; no full-unbounded archive scan or chart replay just to build the overview. Cache by resource, revision, view, perspective and scope; honor existing capture and stale conflicts. Do not allow background requests from one run to update another. Use existing generic read/query services and pinned artifacts rather than giving presentation hooks raw store handles or network.
- If a specialized component is genuinely unavailable, return explicit unsupported capability and propose an enhancement; do not install arbitrary frontend code or render arbitrary JSON by default.

## 5. Quorum-specific user experience and scientific integrity

### 5.1 Common shell and user workflows

The user is a researcher studying agents, not someone browsing a database. Keep the mental model stable across scenarios and evidence publication modes.

| View | Primary question | Generic shell/pack contribution |
| --- | --- | --- |
| Experiment and runs | What question, arms and runs exist; what has completed; what needs attention? | Generic discovery, hierarchy, search, scope/status; pack supplies research question, condition labels, applicable headline measures |
| Overview | What happened and what are the important results? | Generic outcome-first layout; pack declares prioritized findings, benchmark, result and relevant specialized views |
| Comparison | What differs by condition or seed, and what can be concluded? | Generic selection/paired lineage and chart infrastructure; pack defines eligibility/interpretation and uncertainty |
| Timeline & decisions | How did events unfold and what happened at a decision? | Generic time/round controls, ordered evidence and drill-down; pack summarizes domain events and proposed/executed actions |
| Agents & spaces | What did an agent observe, decide and receive? | Generic recorded agent/model/space evidence, memberships, routes, delivery and timeline; pack explains domain meaning and declares useful state facts |
| Outcomes | What was accomplished or produced? | Pack-owned outcome model, schedules, code diff, gains, application-specific artifacts via reusable renderers |
| Evidence | How can I verify this? | Exact original records, logs, state, config, provenance, artifacts, downloads and diagnostic details; accessible, lazy |
| Interventions | What verified operation can I take now? | Existing branch, replay evidence, archive recovery, retry, deletion/confirmation as appropriate; not pack-executable browser actions |

Unify the experience of materialized and critical/indexed/archived runs. Preserve their different data paths, coverage, availability, archive jobs and limits—not a separate navigation mental model. A run with only critical records can show available outcome/decision evidence and clearly label missing history with a deliberate materialization action. Do not materialize archives just to render the new shell. Preserve deep links/old routes and map old numeric tabs to stable logical view IDs; maintain selection, history, filter behavior and keyboard focus. Keep experiment, arm, run and branch lineage distinct.

Progressive disclosure:
1. Overview: question, run/analysis availability, primary outcome, benchmark and caveat, important finding or intervention, a small number of contextual measures and relevant drill-down.
2. Context: charts, comparison, timeline, agent/space info flow and domain-specific outcome panels. Each view answers a task; use targeted controls and state scope.
3. Technical: exact recorded metrics, original records, code/logs/config, lineage, evidence exports and diagnostic details. Keep discoverability and original values. Suppress routine events by default only when the pack has marked them routine and no material failure is hidden; make hidden counts and restoration clear.

Observed visual problem: the checked-in [outcomes screenshot](../../images/workspace-outcomes.png) shows nine similarly weighted metric cards with excessive precision, repeated source and scope headings and little hierarchy; [timeline](../../images/workspace-timeline.png), [charts](../../images/workspace-charts.png), and [trades](../../images/workspace-trades.png) expose dense controls, repeated explanation and low-level rows. These images are historical, not a guaranteed current live view. Re-render current UI with real sanitized fixtures at phase 0.

Conceptual redesign using screenshot values: primary allocative efficiency about 23.5%, immediately explaining $50.73 of $215.63 maximum feasible gains (one simulated run, not a treatment effect); context 67 shares traded, 80 of 100 samples without trades, $164.90 difference from maximum feasible gains; aligned signed buyer/seller surplus -$90.71 / +$141.44; detailed definitions, exact precision, scope, evidence and efficiency-at-executed-volume behind disclosure. Do not display ratios or percentages where their denominator is undefined or imply that uncaptured gains are necessarily achievable under real-world constraints. The pack owns the benchmark and interpretation. The same component grammar must work with a scheduling pack's valid schedule/makespan and a coding pack's task checks/diff; do not hardcode this example as the generic overview.

### 5.2 Scenario examples and pack-specific semantic priorities

| Existing scenario/task | First-view information | Context/details (only if recorded and applicable) |
| --- | --- | --- |
| Market | Research question, primary welfare/capture or relevant market measure, benchmark, scope, failures/completeness | price/volume, trade/execution versus order, distributions by agent, allocation/ownership, period/asset diagnostics, evidence |
| E1 | Primary named outcome across supported paired conditions, completeness and limitations | Eligibility, mode/seed/measurement windows, nested market evidence, replay/lineage |
| Cooperative | Task objective, completed/valid submissions, outcome/evaluation, next or unsuccessful step | Assignment/review/revision, accepted submissions and lineage, proposer/critic interactions |
| Scheduling task | Validity, makespan or completion vs valid baseline | Schedule intervals, conflicts/resource allocation and evaluator evidence |
| Coding task | Accepted/failed checks and task outcome | Changes, recorded diff, test results, version lineage, proposals |
| Toy transfer | Transfer success/rejection, conserved resource and delivery | Balances, recipients/held/received messages, event evidence |
| Communication | Observed transfer/delivery, intervention conditions and task result | Information-flow graph, message/latent payload artifact refs, timing, agent-visible evidence and actual model context |
| Future external pack | Determined by its own task and measurement definitions | Existing semantic vocabulary or approved capability proposal, never a domain-specific core change |

Do not claim all packs already supply all suggested native views. Inventory actual enabled capabilities. Non-applicable data remains omitted/qualified rather than forced into market terminology.

### 5.3 Information spaces and causal/evidentiary safeguards

This is especially important for agent simulation research. Retain the existing [information-space contract](../contracts/information-spaces.md) and [scenario presentation constraints](../contracts/scenario-presentation.md). The UI MUST distinguish publication, advertised description/claims, enforced membership/read/write rights, actual routing/transformation, queued projection, held/delayed/blocked/skipped delivery, delivered agent-visible projection, recorded observation and actual model request/context. A participant label, shared space membership or event filter does not prove receipt, exposure, comprehension, belief, private reasoning or causation. Never substitute researcher-visible world state, another actor's view, redacted original, or later observation for an actor's recorded perspective at a decision. Preserve the actual phase/commit/sequence, prior versus concurrent events, provenance, branch ancestry and observation times.

Separate proposal from accepted action and executed event; market order from fill and settlement; model attempt from committed effect; staged/failed/uncommitted/retried model calls from successful decisions; routine event from hidden or unavailable evidence; scientific inference from evidence. Distinguish simulated time/round from wall-clock execution, fake/scripted/live/mixed mode, exact replay verified versus unverified and descriptive outcome versus causal comparison. No conclusions from shared seeds or branches as though independent replicates. Protect existing source/actor scope, exact artifact linkage and read budget. Record unknowns as unknown. Agent message content, prompts, configs and outputs are evidence, not instructions to the viewer or analysis AI. Never execute bundled code or expose unrelated secret data.

## 6. Baseline audit, migration and architecture debt

### 6.1 What Quorum already does well — retain it

- [ScenarioProtocol and immutable records](../../../src/quorum/core/contracts.py), explicit [registry](../../../src/quorum/core/registry.py), [ScenarioPlugin capabilities and entry-point discovery](../../../src/quorum/core/extensions.py), strict config/codec, domain assembly, deterministic scheduling, model/agent/space runtime, recording/replay, managed storage and analysis publication. The [counter-pack](../../../examples/counter-pack) demonstrates installation without editing the framework.
- [Existing Pydantic presentation models](../../../src/quorum/core/presentation.py) forbid extra fields, identify supported recorded versions and stable labels/series, expose pack-owned events/state/outcomes/panels. Optional hooks include presentation, event_summary, communication_summary, state_facts, explain, applicable_metrics, metric_unavailability, series/series_points, round_metrics, outcomes/outcome_artifacts, summary_record_kinds/summary_event_types/run_summary, analysis_records and critical_artifacts. Preserve signatures/behavior and verify actual implementation rather than assuming the list is exhaustive. Use public contracts.
- [Presentation dispatch](../../../src/quorum/services/presentation.py), [story](../../../src/quorum/services/story.py), [run outcomes](../../../src/quorum/services/run_outcomes.py), [run summaries](../../../src/quorum/services/run_summary.py) and [task panels](../../../src/quorum/services/task_panels.py) already map pack evidence through generic bounded APIs. Preserve read-view pinning, exact metric identity/scope/version semantics, evidence and graph lineage. Some outputs remain dictionaries/conventions instead of strict result schema, and the specialized dispatch can bypass compatibility checks; inventory and close these gaps.
- [Cooperative task composition](../../../src/quorum/packs/cooperative/runtime/plugin.py) merges common cooperation metadata with task presentation/metrics/panels, preserving namespaces. Reuse, don't replace.
- [Architecture tests](../../../tests/core/test_boundaries.py) and [persistence boundary tests](../../../tests/test_architecture.py) already enforce imports. [Python Playwright workspace tests](../../../tests/test_workspace_browser.py), [usability tests](../../../tests/test_usability_browser.py), [presentation tests](../../../tests/test_presentation.py) and many scenario/browser regression cases are an excellent baseline; extend, do not introduce a competing browser harness. React and imperative renderer adapters coexist; consolidate incrementally.

### 6.2 Concrete debt at the reviewed commit (all TODO)

These examples are source-backed, not observations from a current running app. Inspect whole call chains and additional affected files before edits. Keep legacy routes as compatibility wrappers; not all domain references are wrong (pack modules, registered adapters, composition root and tests can legitimately reference domain definitions).

| Priority | Location / evidence | Required target |
| --- | --- | --- |
| P0 | [Generic full run view](../../../frontend/src/run-view.tsx#L66) filters market.efficiency_timeline; portfolio config selects Diagnostics; private_values gate EfficiencyTimeline | Introduce pack-declared available views and panel placement; remove direct market import and raw domain config checks |
| P0 | [Critical run view](../../../frontend/src/critical-run.tsx#L109) checks private_values and has separate summary/view navigation | Same generic shell and capability-aware data adapters as full runs; preserve archive coverage/recovery, chart/timeline/evidence and appropriate missing-history state |
| P0 | [Run summary registry](../../../frontend/src/run-summary.tsx#L4) directly imports MarketRunSummary and maps a single key | Normalize pack summary models, registry validation and declarative default; isolated trusted build-time registered renderer only for justified exceptional visualizations |
| P0 | [Generic task-panel viewer](../../../frontend/src/task-panels.tsx#L70) hardcodes a market artifact/label and key | Pack supplies declared panel, applicable modes and slot; reuse generic panel and validated viewer with fallback |
| P0 | [Experiment Results](../../../frontend/src/analysis.tsx#L151) always mounts ExperimentDiagnostics | Capability-gated domain diagnostics declared by relevant pack; unrelated scenarios never load market service |
| P0 | [API route](../../../src/quorum/web/app.py#L328) directly imports market diagnostics, [services/market_diagnostics.py](../../../src/quorum/services/market_diagnostics.py) imports pack and calculates/domain-formats data, [backfill_diagnostics.py](../../../src/quorum/services/backfill_diagnostics.py) imports market builders | Move domain accounting/interpretation and backfill logic to pack-owned capabilities; generic service supplies read-view, bounded existing artifacts/indexed queries and explicit backfill orchestration. Preserve compatibility routes/commands through dispatch. No pack gets storage internals |
| P1 | [Generic experiment chart](../../../frontend/src/renderers/experiment-charts.js#L51) assumes allocative_efficiency_percent in pending previews | Pack-defined headline/example pending metric and truthful unavailable/pending labels |
| P1 | [Generic inspection service](../../../src/quorum/services/inspection.py#L383) special-cases label for one market metric/version | Pack-provided version-compatible display label metadata or documented legacy adapter; maintain recorded definitions and evidence, don't silently rename a metric under its old definition |
| P1 | [Generic analysis bundle](../../../src/quorum/services/analysis_bundle.py#L88) tells AI to analyze market rules/trades/negotiations | Generic bundle instructions for any scenario, optional pack-owned domain analysis guidance as inert, scoped versioned metadata; preserve existing export scope, artifact integrity and untrusted-content warning |
| P1 | [RecordData](../../../frontend/src/types.ts) is Record<string, any>; legacy imperative/global state plus broad dictionaries/renderer responses | Constrain typed presentation/API boundaries and generated contracts; use explicit validation, stable state ownership and narrow legacy adapters; don't convert all unrelated code for its own sake |
| P1 | [Outcome/summary/panel services](../../../src/quorum/services/run_outcomes.py), [summary](../../../src/quorum/services/run_summary.py), [panels](../../../src/quorum/services/task_panels.py) use optional hook direct dispatch, broad JSON or limited row validation | Uniform capability/record-version/provenance/reader scope checking; validated model/typed row or bounded generic evidence fallback; unknown/missing pack, version, artifact, malformed result and timeout isolated, not an HTTP crash |
| P2 | [Saved screenshots](../../images/workspace-outcomes.png), duplicate control and metric cards, differing available tabs | Human-centered IA, precise scope labels, primary outcomes, on-demand details, reusable accessible visualizations, responsive acceptance |

Prior audit found these leaks despite the existing contract's instruction to avoid scenario-specific framework branches. Do not “fix” by adding a second runtime or moving the same hardcoding into a different generic file. Add mechanical rules that cover the whole shared service/API/frontend dependency graph, not just the core runtime. Scan for additional legitimate and illegitimate references during phase 0.

### 6.3 Compatibility requirements: no simulation-pack rewrite

| Pack/interface | Compatibility expectation | Optional/native presentation migration |
| --- | --- | --- |
| External installed scenario and counter example; no optional presentation | No modifications. Simulation/recording/replay and generic evidence view continue | Add native descriptor only if relevant to user tasks |
| Market | Keep domain simulation, trading logic, evaluation, configs, results, replay, artifact formats | High presentation work: replace bespoke diagnostics, market summary and efficiency timeline leaks with pack-owned projections/declared capabilities and reusable components; preserve all legacy API data/feature parity |
| E1 | Preserve wrapping, nested market decoding, paired-eligibility rules, scenario version and supported metrics | Moderate: compose native summaries through existing delegation |
| Cooperative | Preserve lifecycle, workflow and existing task composition | Low to moderate: update shared presenter with declarative views |
| Scheduling and coding extensions | Keep task evaluators and artifacts, existing schedule/code-diff viewers | Low: declare views and validate existing typed viewer inputs; use approved reusable schedule/diff components |
| Toy transfer | Keep messages and state/metric semantics | Low: map labels/facts/series, optional native views |
| Communication | Keep space/runtime/monitoring and evidence semantics | Scope depends on actual available communication and intervention views; use generic information-flow components |
| Old v1 scenario metadata, explanations, summary renderer keys, artifact panels and historical runs | Read unchanged, preserve IDs/labels/links/capabilities, exact evidence and meaningful old UI | Host owns legacy translation; no retrospective forced reprocessing or data migration |

This is a preliminary estimate, not a tested compatibility matrix. Inventory actually installed external packs and real recording modes. Verify all configured scenarios, including old historical artifact/codec/metric versions, absent/uninstalled packs, archived/critical and fully materialized runs, missing evidence and stale views. Unknown historical metric directions remain unknown; do not fabricate data to populate a view. No modification of external repositories without approval. Fix host compatibility first. Keep any necessary offline backfill explicit, opt-in, scoped and compatible, never as UI read side effect; no live data reset, expensive run or destructive migrations.

### 6.4 Adapter and optional migration procedure

- Establish one compatibility adapter for v1 `presentation()`, run-specific applicable metrics, versions, display conversion, event labels/summary/dimensions/routine/attention, state facts, explanations, exact series/round metrics, conditional view capability, outcome reports, panel declarations and summary artifact/renderer. Bind actual read-view, source run, correct artifact and scope; map to the supported semantic model and layout slots. Generic fallback renders unsupported meaningful data on demand, with the original evidence and reason. Preserve existing APIs and existing v1 clients.
- For new/native scope expose an additive optional typed presentation facet discovered using Quorum's existing entry-point and supported version machinery. Host supplies bounded recorded records/artifact refs and trusted context (run, view/revision, scenario/record/code versions, perspective, filters). Pack supplies pure models, metadata and declared evidence requirements; no raw store access or arbitrary API paths. Domain reducers may run over provided recorded evidence only and retain definitions/provenance. Provide a generic controlled query capability for declared indexed projections/panels if needed, not a per-scenario API endpoint.
- Keep old special renderer/route behavior accessible during migration via a narrow compatibility facade. Route selected view, chart, panel, diagnostics and summary through typed capabilities; map old URLs, tab ids and actions. Remove domain-specific imports only after equivalent evidence and workflows are proven. For supported legacy market API preserve response/dimension and behavior in a pack-owned adapter behind the generic route; unsupported unrelated scenario returns normal unavailable.
- Move core label special-case and pending metric summary to pack's version-aware mapper. A pack-owned analysis note can augment generic evidence-export guide but cannot override safety, provenance or framework instructions. Never change recorded science to match current display.

For an AI author modernizing one pack:
1. Inventory manifest/entry point, configuration versions, existing valid v1 projections, stored outcomes/metrics, actor views, event labels, artifact schema and handles, scientific comparison eligibility, existing UI workflows. Freeze sanitized positive/negative golden fixtures.
2. Write IA/user task sheet and data-to-model mapping, including units/scope/denominator, applicability, missingness, traceability/perspective, comparison prerequisites and evidence requirements. Select approved intents/components and priorities.
3. Implement a separate pure mapper/presenter under the pack or task extension. Derive from provided pinned evidence only; preserve domain definitions, recorded results/config/codec and existing hooks. Do not introduce unrelated state changes or custom JS.
4. Declare the optional native presentation capability, version, slots and allowed filters/actions. Keep v1 hooks and old host compatibility. Do not create custom endpoints, modify core, or inspect frontend internals. If no existing component can express the requirement, follow Section 7 capability proposal.
5. Run pack preflight, schema/mapping/invariant and contract tests, old v1 fixture round-trip, same/new scenario coexistence, missing/malformed/version mismatch and actual offline run/record/replay/ingest/Explorer tests. Verify all relevant publication paths, browser flows, source links, scope, performance and no changes to another pack.
6. Roll out optional native UI after parity, keep a documented rollback to v1/legacy renderer without mutating old records. Report availability, known gaps and actual checks; unavailable services are NOT VERIFIED. Only update external pack repositories if separately authorized.

## 7. AI authoring kit and extension governance

AI agents do not get permission to invent the system. Every extension MUST start from public docs, schema registry and runnable template, not grep-and-copy internal implementations. The extension should live outside the core application when possible. Make documentation machine-oriented and human-readable; exact signatures, required versus optional, defaults, valid examples, invalid examples and actionable errors. Link normative sources, avoid duplicating rules in prompts that can drift.

### 7.1 Required authoring artifacts

Implement and keep synchronized:
- Public canonical JSON schemas, generated frontend types and language-neutral contract examples (minimal, complete, incompatible version, missing/null, invalid fields, reference mismatch). Define maximum sizes and allowed options; discriminator per component type.
- Component registry/capability catalog with intent/model schema versions, allowed action events/slots, standard state behavior, example screenshots/fixtures, usage and non-use cases.
- Starter pack template for declarative presenter (externally installable through the existing quorum.scenarios entry-point contract; no frontend build dependency for declarations), example existing v1 adapter, mixed-pack fixture and custom component template. Exact quickstart and runnable commands, validation/preflight, debug errors, lifecycle and compatibility.
- One external author contract harness, offline and deterministic. It can validate a manifest, sample requests/replies, declarations, bindings, evidence refs, metric invariants, unknown versions, and fixture render. It reports specific fixes, not just failed. No access to production environments required.
- Reference designs and wireframes; design token catalog; UI behavior/route matrix; test selectors based on roles/labels and stable ids. Document how to add an intent vs model vs component vs view vs adapter, and when *not* to add anything.
- Test fixture directories per pack/view; synthetic normal, sparse, malformed, error, delayed, large, historical, mixed-pack. Maintain portable testing interfaces so new packs can run contract tests without installing core frontend dependencies.
- Machine-enforced architecture import/dependency graph, registry/schema synchronization, no forbidden dynamic renderer or custom styling paths, no hidden side effects, no unknown action/intent/model, no ad-hoc pack-name conditionals in shell. Typed build/lint, runtime validation and contract tests. Every exception is narrowly documented and independently reviewed; no suppressions just to pass CI.

### 7.2 Capability-proposal template for a genuinely new component

Record: research task not solvable by existing intents; actual example data shape; why composition/table/graph/etc. is insufficient; ownership decision (pack-owned specialized renderer by default when scenario-specific, genuinely domain-agnostic capability only when demonstrably justified); semantic concept and namespaced identity; proposed intent/model/schema and slots; alternative/fallback; state/error/empty behavior; bounded input and performance; formatting and units; a11y and keyboard/text equivalent; responsive and interaction contract; registry/version compatibility; synthetic fixtures/negative cases; screenshot/task tests; expected reuse; rollout/rollback. Require independent design and architecture review, implementation inside the registered renderer boundary, and automated verification. Only the approved capability is added. No silent fallback that misrepresents data. Revalidate existing packs and examples before merging. New app-only shell features require a separate product decision.

### 7.3 Integrate with AGENTS.md and CLAUDE.md

Keep root instructions short and reference this normative file. Merge rather than overwrite existing instructions. Maintain the Quorum-specific brief, schema/catalog and authoring kit in this repository. Do not import or share code with another application. External pack repositories link to the exact compatible public version/commit and local fixtures, not undocumented core internals. Suggested instructions (adapt paths once implemented):

~~~text
For any UI, plugin, or presentation work, read docs/specs/proposals/ai-first-ux-refactor.md,
the application UX brief, published schemas/component catalog and pack
contract first. Follow the approved Quorum refactoring plan and existing AGENTS
instructions. Select the smallest supported extension point from the
catalog. Do not write custom UI code for ordinary plugin data. Use only
approved semantic models, intent identifiers, slots and action handlers.
No core edit, domain-specific shell branch, arbitrary HTML/JS/CSS, raw
record dashboard, unregistered widget, implicit capability or wire change.
If no supported composition fits, submit a component capability proposal;
do not invent one. Preserve old plugins, IDs, routes, artifacts and flows.
Use the templates and write realistic positive/negative fixtures, contract
tests, browser task and accessibility tests. Run the documented commands
and two independent UX review passes. Fix and rerun; record screenshots,
actual results, assumptions, skipped checks, compatibility and rollback.
Do not claim design approval, test results or live compatibility without
evidence. Stop on an unmet gate. Do not weaken tests to reach green.
~~~

### 7.4 Specialized agent prompts (roles may be separate fresh contexts)

Use independent agents or isolated reviewer contexts; give critics actual artifacts and task/evidence, not the implementer's self-assessment. Do not pretend independence if only the same agent/context is available; record limitation and run the strongest available scripted checks.

| Role | Assignment / output |
| --- | --- |
| Product designer | "Do not code. Identify users, jobs, primary questions, frequent and high-cost tasks; define outcomes, success criteria, and scope. Challenge features that do not serve a task." Output brief and task list. |
| UX architect | "Map navigation and user journeys against the brief. Classify information by priority/disclosure, eliminate clutter, propose three alternatives with trade-offs, choose one and produce responsive wireframes for all states." Output IA sheet and decision. |
| Information designer | "Map domain facts to canonical semantic models; specify metric meaning, units, direction, comparison, confidence and provenance. Expose evidence and caveats. Reject invalid ranking and unnecessary charts." Output data-to-view map and fixtures. |
| Visual designer | "Apply central design tokens and known patterns; render realistic wireframes including narrow/large/error states; improve hierarchy, spacing, accessibility and density. No arbitrary plugin styling or copying proprietary interfaces." Output annotated design. |
| Extension author | "Develop only from public SDK/schemas/catalog/template. Prefer declarative spec and pure mapper. No core changes; validate output and return runnable examples, fixtures and contract tests. Report unsupported capability rather than inventing." Output external extension. |
| Frontend engineer | "Implement approved engine/shell/component at correct layer; preserve old APIs and workflows; enforce schemas, deterministic rendering, failure/recovery and responsive states. Add integration/browser tests; do not change scientific results." Output diff and command evidence. |
| Independent visual/UX critic A | "Inspect actual screenshots/DOM on the running application, not just code. Evaluate five-second understanding, hierarchy, pressure on primary action, clutter, legible chart labels, cross-plugin consistency, all states and accessibility. Remove or consolidate needless UI. Give severity, screenshot, location, repro, user impact, and proposed minimal fix." |
| Independent task critic B | "Start with a fresh browser and the task brief only, not implementation knowledge or selector instructions. Try realistic tasks across packs, unknown/legacy and failure cases. Record completion, accuracy, interactions, time, obstacles and evidence. Test keyboard and mobile. Do not accept screenshots as proof of functionality." |

Feedback must be reproducible, actionable and prioritized. Reviewers can veto release on failed gate and recommend removal or consolidation rather than adding more controls. Iterate implementation, test and repeat reviews after meaningful changes.

### 7.5 Clean-room AI extensibility acceptance test

Provide an independent AI author only the published Quorum pack SDK/contracts, schema files, registry, template, fixture and public API. Have it implement an external, installable scenario pack (start from the counter-pack example, then use a genuinely different small deterministic scenario): strict domain configuration, legal actions/events, measurements, a declared run overview, a comparison and evidence/decision drill-down. Run, record, replay, ingest and render it beside an unchanged old pack; exercise an unsupported-intent negative case. Test the approved new-component process separately if needed. Require no framework repository changes, no changes to another scenario pack, no paid provider calls and no reliance on undocumented internals. It must finish without modifying core, internal imports, inventing fields or undocumented manual workarounds. Record confusion/failed assumptions, time/attempts, any core edits, documentation gaps, and test evidence. Improve docs/contracts and repeat until it succeeds. Measure percent of routine extensions achieved solely through declarations, defects escaping validation, reuse of existing components, compatibility failures, and time/effort to extend. Do not optimize for arbitrary code volume.

## 8. Automated UX verification and release gates

### 8.1 Test pyramid and fixture matrix

1. Pure mapper, compiler and registry tests: semantic metric identity/units/direction, strict model/intent schemas and reference integrity, finite values, nullable/missing reasons, allowed filters and actions, deterministic rendering, namespace conflicts, old/unknown versions, absent capabilities, runtime fallback, localized invalid sections, renderer lifecycle. Test no domain imports/field-specific conditionals and no rendering-time I/O. Explicitly validate numeric precision and conversion (including negative, zero, ratios, minor units, integer timestamps, denominator absent and percent vs percentage points).
2. Pack contract tests: actual installed entry point, validate/run/replay with scripted fixtures, stable codec/action/event/metric metadata, no forbidden dependencies, supported versions, correct comparison eligibility, pure read transformations, scope and perspective, read-view/commit/source identity, and binding of artifacts and exact positions. Validate authorized visibility and no domain content leak. Test original v1 methods, optional hooks and old recorded data unchanged. Use fixtures for each bundled and external pack as applicable.
3. Generic application integration tests: existing API routes and payloads, read views/revision conflicts, experiment hierarchy, lineage and branch, critical and full history, archive retention/materialization, publication/ingestion and recovery, both file storage and PostgreSQL/MinIO if claiming both. Use disposable fixtures and explicitly authorized services; no production cleanup, paid models or training. Preserve all previous tests and assertions, no weakening to get green. 
4. Frontend component tests: React/TypeScript type/build/lint, existing Vitest and component tests, semantic state/rendering, accessibility, text equivalents, malformed/missing/long/large data, keyboard/focus/action, component registration and compatibility. Check real data-flow from pack through API to rendered view, not only isolated fixtures.
5. Playwright actual browser and end-to-end workflows: extend the existing Python tests, not a second competing Node-based browser framework; use synthetic deterministic data and test apps, not production endpoints. Capture actual screenshots, traces, console/network errors, interactions/provenance, zoom/mobile behavior, performance budgets and independent visual/task critics.

Required matrix: v1 pack without new hints, native supported pack, unknown schema or renderer, incompatible scenario/codec/metric version, uninstalled pack, malformed optional section, empty/missing/unavailable/invalid/stale/partial evidence, pending publication/import, live fake/scripted/live-mode metadata, one run/many arms/high-cardinality histories, multiple scenarios, stable and duplicate local ids, zero/negative/missing values, out-of-range and no bounds, metric divisor/precision, incompatible comparisons, failed/queued/running/completed/stopped, rejected actions, failed branch/materialization, slow/reordered responses, stale read views, unavailable artifact and unknown source. Include exact old saved artifacts and lineage, multi-seed paired/non-paired comparisons, common axis, scope after filters and explicit coverage mismatch. For information spaces: two readers with differing delays/transformations/redactions, held item, nonmember, write rejection, model failure/retry and actual recorded request; prove UI distinguishes publication, receipt, and evidence of exposure. Add per-renderer edge cases.

### 8.2 Playwright procedure and visual review

Keep the existing `playwright` Python dependency and pytest browser fixtures defined in Quorum. Inventory the actual test harness, browser launch protocol, fixture setup and frontend build commands. Document exact reproducible run commands after implementation; avoid inventing an existing test runner. At minimum run existing frontend type/lint/Vitest/build and existing pytest browser/API/contract suites including [test_workspace_browser.py](../../../tests/test_workspace_browser.py), [test_usability_browser.py](../../../tests/test_usability_browser.py), [test_explorer_browser.py](../../../tests/test_explorer_browser.py), [test_presentation.py](../../../tests/test_presentation.py), [test_critical_browser.py](../../../tests/test_critical_browser.py), [test_market_summary_browser.py](../../../tests/test_market_summary_browser.py), [test_task_panels_browser.py](../../../tests/test_task_panels_browser.py), [test_scale_browser.py](../../../tests/test_scale_browser.py), [test_chart_budget_browser.py](../../../tests/test_chart_budget_browser.py) and all affected existing tests. Execute `uv run --locked pytest` suites and `uv run --locked ruff check .`, `uv run --locked mypy`; frontend existing npm scripts `npm ci`, `npm run check`, `npm test`, `npm run build` from frontend, adapting actual commands to checkout. Browser dependencies/runtime and fonts pinned; test offline where practical.

Use a browser against the actual locally served built app and disposable synthetic recorded data; do not infer behavior from mockups. Test desktop 1440×900/1024×768, tablet 768×1024 and narrow 390×844/320 CSS px; Chromium currently supported, other engine(s) and actual mobile where feasible. Test zoom/reflow and keyboard separately. Locate actions by accessible role/name; use stable test ids only where no semantic locator exists. Wait for observable data-ready state, not arbitrary sleeps. Exercise actual delayed/stale/reordered responses and error/retry; collect and assert expected console/HTTP errors separately so real failures are not suppressed. Run actual accessibility checks (axe or equivalent integrated into Python harness) plus keyboard/manual smoke; do not claim a11y based on automation alone.

Illustrative Playwright test shape (proposed accessible labels/fixture; not currently executable code; use the actual harness and approved design):

~~~python
def test_outcome_to_recorded_evidence(browser_app):
    # Use an isolated deterministic fixture, not a live store.
    # Fixture setup/names must follow the existing harness.
    page = ...  # obtain the fixture's authenticated page
    page.get_by_role("link", name="Synthetic market simulation").click()
    expect(page.get_by_role("heading", name="Simulation outcome")).to_be_visible()
    expect(page.get_by_text("23.5%", exact=True)).to_be_visible()
    page.get_by_role("button", name="Measurement details").click()
    page.get_by_role("button", name="Recorded welfare evidence").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("button", name="Recorded welfare evidence")).to_be_focused()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path="artifacts/overview.png")
~~~

Testing procedure:
- Baseline and screenshots: capture current reference journeys and each changed view/state at desktop and narrow widths, including old and native scenario packs, critical vs materialized history, mixed conditions and error/loading states. Pin viewport, time/data/fonts, turn animations off or wait for readiness, mask only truly volatile non-informational pixels. Review full-page and key-region screenshots and visual diffs, not just image hash. Save screenshot/trace/axe/report/fixture/build/version reference. Never commit private evidence/secrets. Only approve updated goldens after semantic/functional parity and manual/critic visual check.
- Visual audit: clipping, overlap, alignment, readable chart axes/units/legends/labels, focus, row/column association, contrast, readable precision and hierarchy, empty/partial/stale and disabled/retry states, restrained spacing, no redundant controls, no unintended page-level horizontal overflow. A locally scrollable genuinely two-dimensional table/chart is allowed with accessible alternative. Review screenshots full size; fix and rerun changed view.
- Task audit: open experiment, find question/condition/current run; compare results to baseline with correct scope and direction; inspect underlying exact metric/evidence; understand what an agent observed, when message published/delivered and what request contained; trace proposal, legal response and recorded actual action; select timeline/round, chart point, state and artifact; filter and preserve context; find and inspect historical/critical run; branch from verified checkpoint where supported and confirm result on fixture; recover failed/pending ingestion/archive, download/export and exercise deletion confirmation only on disposable data. Switch between disparate scenario packs, return to prior context, open old deep link and compare selected conditions. Test keyboard-only and mobile interaction in each high-value workflow.
- Scientific and functional checks: use actual recorded reference values, exact IDs/time/phase and commit; test evidence missing/not recorded versus zero; erroneous/incomplete/failed and comparable vs incomparable; conditional panel/action availability; never infer evidence. Verify charts use stored measurements and filter scope, not raw event reconstruction. Assert legacy routes/actions and old state show equivalent data/behavior.
- Performance: capture baseline and final request count/latency, TTFB/first meaningful overview, JS payload and render/time, memory, bytes/read count, chart point/page size, exact evidence interaction and cross-run load on representative small/large fixtures, using non-competing measurements. Existing [performance guide](../../performance-implementation.md), [critical analysis](../../critical-analysis.md), and [large-run/chart tests](../../../tests/test_chart_source_budget.py) define existing constraints; never weaken to pass. Preserve paginated discovery/detail-before-hierarchy, lazy/bounded chart/artifact reads, cache and pinned revision, no full archive loads where unnecessary. Establish budgets from baseline and agreed goals, enforce measurable budgets; document and approve regressions. No costly paid provider calls. Remote backend/out-of-environment checks not performed are NOT VERIFIED.
- Keep two genuinely independent UX reviews in addition to two code sweeps; if independent contexts or tools are not available, explicitly record the limitation, perform strongest possible scripted checks but don't claim independent acceptance. A visual critic must review actual rendering; a task critic must perform actual tasks from a task brief, not implementation instructions. Include usability evidence and severity/rationale.
 
### 8.3 Accessibility requirements

Target WCAG 2.2 AA and independently test; do not claim conformance solely from axe. Use semantic native controls, labels, accessible names, landmarks and headings, meaningful focus order, visible focus, keyboard access, escape/close dialogs, focus restoration, text alternatives for data visualizations, accessible tables and data export, no color-only meaning. Minimum contrast: 4.5:1 normal text, 3:1 large text and relevant non-text UI indicators; verify applicable exceptions rather than blindly asserting compliance. Target controls at least 24x24 CSS px under applicable WCAG rule, prefer 44x44 for touch where feasible. Support zoom/reflow (320 CSS px width except inherently two-dimensional content with accessible local scrolling), reduced motion, explicit status messaging/appropriate live announcements, avoid hover-only controls and inaccessible drag-only interactions. Check keyboard manually/scripted, a screen-reader smoke where available, and actual mobile devices/human participants when practical. Report automation limitations.

### 8.4 UX evaluation rubric and acceptance criteria

Score each dimension 0 (fails/blocker), 1 (bad), 2 (usable with significant friction), 3 (acceptable), 4 (excellent). Weight as below and compute sum(weight * score/4) out of 100. Each reviewer provides concrete observed evidence and severity, not just a number. Default gate 85/100 and no dimension below 3; unknown/unexecuted mandatory check is not a pass. Tune the goals explicitly from real task baseline, never loosen to pass. Accessibility, data truthfulness, functionality, compatibility and irreversible-action correctness are hard blockers regardless of score.

| Dimension | Weight | Observable evidence |
| --- | ---: | --- |
| Information hierarchy and orientation | 15 | Can explain purpose/current outcome within ~5 seconds from first view |
| Semantic accuracy, trust and evidence | 20 | Correct units, baseline/direction, missing states, provenance and user decision |
| Workflow/task success | 20 | Required tasks completed correctly, frequent workflows generally 1–3 interactions from relevant starting point; record steps and time |
| Visual clarity/density | 10 | No redundant/filler elements, raw data only when needed, readable labels and spacing |
| Cross-pack consistency/extension fitness | 10 | Common mental model and controls; no core changes for routine scenario pack |
| Accessibility | 10 | Keyboard/focus/labels/contrast/reflow/alternatives plus axe checks |
| Responsive behavior | 5 | No unintended page overflow/clipping; touch controls and relevant data usable |
| State/recovery/accessibility of evidence | 10 | Empty/loading/error/stale/partial, retry, trace and artifacts, no misleading success |

Two mandatory independent UX passes (in addition to code bug sweeps): A visual/heuristic critic inspected screenshots and real interface; B fresh task simulation and interaction critic. Run after each meaningful UI stage and again on final build. Fix blockers/high findings, add regression tests and repeat as necessary. AI critics approximate humans; no claim of participant usability/accessibility certification without actual participant evidence.


## 9. Implementation to-do and acceptance gates

The owner has commissioned the refactor; work on `refactor/ai-first-ux` only. Follow the [phased execution plan](../plans/ai-first-ux-implementation-plan.md), canonical checkout and concurrent-work instructions; use small reversible commits and existing review workflow. After all eight phases and both sweeps per phase, perform full end-to-end validation and then an additional end-to-end bug sweep before final acceptance. Do not merge into main without owner approval. No cross-project code sharing. This to-do does not change the current runtime, provider contracts, launch/auth policy, scientific definitions, storage records, replay evidence, deployments, research experiments, other repositories or any live data. Do not start a backfill, destructive reset, expensive simulation, or deploy without authorization. For future stages, record current HEAD and actual worktree status; keep implementation and validation logs separately dated.

### Phase 0 — Baseline and product definition

- [ ] Resolve actual HEAD, canonical checkout and dedicated refactor branch, existing instructions, current worktree changes, enabled/discovered packs and real recording topology.
- [ ] Inventory public SDK/entry-point contracts, existing configuration/codec/metric/presentation schemas, API paths/actions, old deep links, exact artifacts and installed extensions. Trace all domain-specific branches/imports, legacy renderer keys, generic services and query scopes. Distinguish legitimate pack ownership from leaks. Record baseline compatibility matrix and known defects.
- [ ] Capture existing fresh automated suite outcomes, Playwright screenshots, performance measurements, exact task flows and sanitized source fixtures. Include historical old version, archived/critical vs materialized, mixed scenarios, absent pack, delayed/stale and failures. No invented counts.
- [ ] Define primary user tasks/use cases and IA for each current view. Propose at least three substantive redesign alternatives for the important workflows; compare trade-offs, selected approach and approval status; create responsive realistic wireframes, design tokens, state examples and acceptance criteria. No code-first layout.
- [ ] Gate: documented current behavior, feature/API compatibility, known failures, actual test and performance baseline, redesign approval or recorded assumptions under delegated scope; all unresolved blockers explicitly handled.

### Phase 1 — Semantic contracts and compatibility

- [ ] Define independent presentation version and discriminated models; reuse existing Pydantic and public scenario interfaces. Specify exact model, section, metric, evidence/action/filter/ref/state semantics and allowed slots, components and limits. Implement version negotiation and explicit capability discovery via existing entry points.
- [ ] Generate JSON schema and TypeScript type/catalog; implement strict schema and semantic validator with actionable errors, minimal/complete/negative fixtures and preflight tooling. Ensure no new mandatory frontend dependency for ordinary external pack.
- [ ] Implement v1 compatibility adapter for current metadata, all optional hooks, stored legacy data and missing/unsupported versions; no existing provider edits, no state migration. Validate all generic output paths uniformly. Keep v1 API response and path semantics; explicit fallback.
- [ ] Gate: existing v1 packs and fixture results unchanged, native example validated, invalid/unavailable outputs fail safely, exact provenance, metric semantics and capability decisions tested. Confirm no accidental scientific change or archive load.

### Phase 2 — Deterministic UI engine and shared components

- [ ] Establish deterministic compiler, controlled semantic component registry, design system, typed API and state/lifecycle architecture. Port/reuse existing functional components and renderers behind their approved interfaces. Document allowed modes/options/outputs.
- [ ] Implement catalog primitives and controlled renderer registration, fallback, scoped actions/evidence and progressive disclosure. Serve meaningful views on actual app fixture data; no arbitrary renderer JS/CSS or pack-specific shell branch.
- [ ] Extend architecture enforcement to generic application services, API, frontend imports and domain-specific assumptions. Require catalog/schema/generated types synchronization; lint/type gates and negative fixtures. Explicit exceptions only for composition root, isolated legacy compatibility adapters, and tests; no permanent ad-hoc special cases.
- [ ] Gate: native + legacy fixture rendering and accessibility/UX critics, deterministic outputs, invalid schema/type fail with reason, cross-scenario isolation, no current UI/API regression.

### Phase 3 — Common shell, critical/full history and UX

- [ ] Implement approved IA/layout in stable shell: experiment hierarchy, overview, comparison, timeline, agents/spaces, outcomes, technical evidence, recovery/commands. Show outcome and scope before raw detail; consolidate controls and hidden advanced content.
- [ ] Unify critical vs full/materialized UI using adapters for actual coverage and existing retrieval paths; keep archive/revision and lazy bounded APIs; preserve current filters, deep links, run/tab selection, exact point/event/branch/agent context, status/confirmation.
- [ ] Port existing user workflows incrementally, keep rollback to old shell until parity. Add responsive/keyboard/ARIA/empty/loading/error/stale/partial behavior and accessible visualization alternatives. Test old and new, large/small fixtures, multiple scenarios, races and current app builds.
- [ ] Gate: verified feature and route parity, accessibility, two UX critic passes, actual task completion and performance baseline no unexplained regression.

### Phase 4 — Move domain-specific leaks into scenario packs

- [ ] Market: move hardcoded portfolio/private-values tabs and filters, efficiency timeline and diagnostics, renderer mapping, experiment results and chart/pending preview into pack-owned declarative models, projections and supported resources, reusing generic components where possible; specialized only after capability proposal. Preserve existing market endpoints as compatibility wrappers.
- [ ] Move market accounting/diagnostic/backfill code out of generic services into public pack capability/adapter; keep generic read/query/budget/store and offline job orchestration. Move label override into compatible pack/legacy mapper; generic bundle instructions plus optional pack-owned domain analysis guidance. Audit all other leaks.
- [ ] Keep known legacy summaries/renderer keys and evidence unchanged; support unsupported pack and missing artifacts. Add architecture tests with deliberately failing forbidden imports/field-name checks and valid examples. Do not alter scientific results or replay.
- [ ] Gate: no domain imports or conditional business rules in shared UI/services, old legacy market functionality and native presentation parity verified through actual recorded data, no unrelated pack regression. Domain ownership measured by actual extension tests.

### Phase 5 — Adapt remaining packs and tasks

- [ ] Verify E1 nested delegation and paired validity unchanged; cooperative runtime composition, scheduling/code-diff, communication/information flow and toy transfer retain their existing results and features; use native declarations wherever valuable.
- [ ] Maintain compatibility with existing external packages without source changes. Provide optional pack migration guide, representative examples and matrix; per-scenario mode/metric applicability and old formats explicitly tested. Never require all packs to modernize together.
- [ ] Gate: all discovered available packs have demonstrated contract/fallback and offline end-to-end behavior; unsupported external integrations flagged NOT VERIFIED, no false parity claims. Both publication paths where applicable; storage backends when claimed.

### Phase 6 — AI authoring and mechanical governance

- [ ] Publish authoring documentation, schemas, registry introspection, exact supported signatures/commands, starter pack, templates (including capability proposal, IA and test fixtures), legacy mapper example and optional custom renderer example.
- [ ] Update existing pack contract docs and short AGENTS.md/CLAUDE.md integration after implementation with links; merge rather than replace rules. Prevent ad-hoc names, core modifications and bypasses through executable contract and architecture checks. CI must execute the actual browser suite (not just syntax) with bounded realistic fixtures.
- [ ] Perform a clean-room AI authoring exercise on a novel deterministic scenario using only public docs, SDK and starter, no edits to Quorum core, services or shared frontend. Record all undocumented assumptions/failures, improve docs/contracts and repeat. Verify independent extension install/discovery, simulation, round metrics, replay, ingestion, UI/compare/agent evidence and invalid presentation rejection.
- [ ] Gate: author can complete all ordinary extension work without human code editing, new grammar only via explicit capability proposal, passing contract/architecture checks and external pack demonstration.

### Phase 7 — End-to-end quality, performance and rollout

- [ ] Full end-to-end regression across original and new interfaces, legacy and current packs, critical/full history and both storage backends where available, pinned read views, old artifacts/links, workflow actions, branch/replay evidence, info-space scope and exact measurements. Use only offline fixture or authorized low-cost environment.
- [ ] Playwright viewport/flows/a11y/performance/screenshot matrix; independent UX visual and task critics, rubric results, usability evidence, fix and repeat. Verify no unsupported or unused controls, clipping, misleading data or lost evidence.
- [ ] Run full repository validation appropriate to change (pytest suites, type/build/lint, contract/architecture/CI and browser tests); make final static/contract and dynamic/adversarial bug sweeps, resolve confirmed defects and rerun. Keep prior coverage/thresholds or documented approved exceptions; do not invent a threshold not established in this repo.
- [ ] Compare performance to fresh baseline; no unexplained latency/request/memory or budget regressions. Document migration, opt-in switch/fallback, operational rollback without rewritten historical records. Only move default when parity and acceptance established; no unapproved deprecation or deployment.
- [ ] Gate: all mandatory checks run and pass, no unresolved blocker/high defect, existing data and functionality preserved, compatibility proven where accessible, limitations stated and approvals tracked. No claim of live research validity from deterministic fixtures.

### Phase gate and report template (required after each)

Every phase runs two distinct bug sweeps **after implementation**: A independent static/contract/architecture review of diff and affected call sites (boundary, validation, semantics, identity/version, APIs, state, source/visibility, failure paths); B dynamic/adversarial checks from clean fixtures (old/new mixed use, invalid payload, error/retry, timing races, stale revision, data/pagination limits, storage/recording/recovery, browser where applicable). Fix confirmed issues, add regression tests, rerun affected checks and baseline/full suite as warranted, re-review significant changes. For meaningful UI phases, also run two separate independent UX reviews per Section 8. A failed mandatory check blocks progression; report skipped/unavailable checks and why, not a pass. Use the existing project check/development cadence rather than rerunning costly unrelated suites unnecessarily.

Each dated report records: baseline and final SHA, requirement status, changed files/layers, actual commands/environment/runtime/test counts/exit codes, coverage where measured, fixtures and screenshot/trace paths, bug sweep A/B findings/severity/repro/fixes, UX critics and scores, compatibility and actual real-vs-fixture checks (NOT VERIFIED if unavailable), before/after performance, uncertainties, decisions/assumptions, migration/rollback, remaining risks, approval/exit verdict. Do not claim visual, independent, accessibility, performance or live compatibility acceptance without direct evidence.

### Final definition of done

- [ ] Quorum is independent and owns the generic engine/runtime, application services, shared navigation, data reading/recording/replay/analysis infrastructure and semantic UI engine. All ordinary scenario-specific simulation logic, scientific evaluation, presentation intent, metric definitions and projections remain in scenario/task pack.
- [ ] New ordinary AI-authored packs are installable and can run, record, replay, compare and display rich scenario results without framework edits, invalid contracts rejected and executable boundary enforcement. Truly exceptional generic components use reviewed registration and documented schema.
- [ ] Common outcome-first, accessible responsive shell; validated declarative presentation, progressive disclosure, scientifically correct data and visible scope, source/agent perspective, no raw database dashboards, no domain-specific conditional code in generic surface, no duplicate shell for archive states.
- [ ] Existing pack interfaces, SDK, API paths, historical recordings, artifacts, results, configs, deep links, replay/branch actions and workflows remain valid. Optional modernizations do not force existing packs or rewrite history.
- [ ] Complete actual contract/unit/integration/Playwright/a11y/performance results, two independent UX critics and two code sweeps per phase, no unresolved critical/high findings, clean-room AI authoring passed, actual compatibility matrix and unverified integrations explicitly marked.
- [ ] Self-contained Quorum docs, specs, catalog, runnable templates, validator, tests, governance/agent instructions and rollback. No dependency on Researcher or any shared cross-repository package. No false claims that this planning document itself implements any feature.

### Future implementation prompt (copy when the owner authorizes)

Refactor Quorum in stages using this TODO as the target specification and the [phased execution plan](../plans/ai-first-ux-implementation-plan.md) as the required branch and gate protocol. Read current AGENTS.md and all existing scenario, presentation, task, runtime, information-space, round-metric, publication and read-view contracts first. Preserve all existing simulation behavior, pack entry points/optional hooks, API/recorded evidence and UI workflows, and keep Researcher and other applications fully separate. Establish baseline inventory/UX design and approvals, then implement a deterministic declarative renderer, versioned strict semantic contracts, legacy adapters and native optional capability through Quorum's own scenario discovery. Move every scenario-specific interpretation, visualization declaration and diagnostic computation out of shared shell/services into the owning pack or task extension; generic engine, storage/query and UI rendering/actions remain framework-owned. No custom frontend code for routine declarative extensions; specialized scenario UI components/visualizations remain pack-owned behind reviewed trusted registration. No raw scenario-config guessing, no new core branch per pack, no external repo edits, no scientific results or historic data changes. Make standards executable through schema/contract/dependency/registry checks and an independent clean-room AI scenario-pack exercise. Complete phases in order with two static/dynamic bug sweeps after each, two independent actual-browser UX reviews for meaningful changes, Playwright/a11y/visual regression, task/performance and full end-to-end compatibility testing. Use existing tooling and properly scoped offline fixtures; no paid or live run, destructive migration, unrelated deployment change or unapproved deprecation. Record exact evidence, risks, limitations, rollback and unverified systems. Stop on failed gates and do not report tests not executed.
