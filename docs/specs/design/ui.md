# Quorum UI design specification

## Information-space inspection requirements — 2026-11-30

Use the [presentation contract](../contracts/scenario-presentation.md) and
[information-space contract](../contracts/information-spaces.md) when interpreting
knowledge or communication. Distinguish source creation, publication, pending/
held delivery, actual receipt, and inclusion in a decision/model request. Space
membership, event participation, and a browser filter cannot establish receipt.

Researcher inspection can expose world/source lineage, but an agent perspective
must display only recorded delivered projections, redaction and visible time.
Never fill missing agent facts from a researcher snapshot. Label agent-written
beliefs separately from authoritative facts; memory panels remain subject to the
[deferred memory spec](../proposals/agent-memory.md). Missing history means unknown,
not zero or proof of no communication.

Show configured space/route differences when explaining information treatments;
do not infer causality from a route diagram or grouped timeline. Comparison and
branch views must respect checkpoint cutoffs, pending deliveries, and descendant
isolation. Tests should include unequal reader access, delayed/redacted receipt,
held deliveries, and no publication-as-receipt claim.

These are interpretation and acceptance requirements, not a claim that a topology
editor, comprehensive memory panel, or agent-authorized retrieval API exists.
The current explorer is an authenticated researcher tool; a perspective selector
is not a security boundary. Preserve the status of proposed APIs below.

Implemented presentation update (2026-11-28): the current default run view is
Overview / Timeline & decisions / Technical evidence. Pack metadata owns condition
labels, metrics, units, scope, event labels and summaries. Raw metrics/configuration
and downloads are technical disclosures. State, chart data and prompts load on
request. The run table shows condition, study, seed, status and planned end time.
Use [UI usage](../../ui-usage.md), [pack contracts](../contracts/scenario-presentation.md), and
[review evidence](../../ui-design-review.md) for delivered behavior. The broader screen
and API designs below remain targets wherever not explicitly implemented.

Status: the explorer includes confirmed single/bulk run deletion, phase 4 synchronized recorded inspection, series and descriptive comparison, plus YAML/.env-configured CLI lifecycle commands; see [implementation evidence](../../ui-implementation.md) and [startup/usage](../../ui-usage.md). Saved statistical analyses and execution/fork capabilities remain deferred. The full API catalog below is the target contract, not a claim that every listed route exists. Updated November 28, 2026.

This is the canonical UI design spec. It consolidates the run-explorer discussion and mockup, roadmap R8.3's tree/timeline/inspector/diff, and storage-design section 8's UI-facing requirements. Maintain screens, interaction behavior, and all UI API plans here. The storage design remains authoritative for persistence and lifecycle invariants; historical source exports are retained rather than deleted.

Navigation: [screens](#3-screens), [analysis](#4-analysis-workflows), [storage mapping](#6-data-and-service-requirements), [web API](#65-web-server-api), [service API](#66-application-service-api), [storage API](#67-storagebackend-api), [shared contracts](#68-api-contracts-and-consistency), [delivery](#8-delivery-phases).

## 1. Purpose

Build a run explorer with a branching debugger. The primary workflow is:

**Find a result → inspect what happened → compare alternate continuations → fork a new experiment.**

The UI must help researchers explain differences between runs and determine whether they persist across repeated episodes. Synchronized comparisons take priority over graph decoration. The branch tree provides navigation; traces, state differences, and statistical results provide evidence.

This document records the UI discussion and interactive mockup. All mockup values are synthetic. The mockup demonstrates branch selection, time scrubbing, event inspection, and a fork preview; it does not launch runs.

Related specifications:

- [Technical design](technical-design.md): execution, metrics, visibility, replay guarantees, and E1 methodology.
- [Market scenario pack](market-spec.md): domain state, interventions, and metrics.
- [Implementation plan](../plans/implementation-plan.md): framework-first implementation and specification precedence.
- [Roadmap](../plans/roadmap.md), R8: branching and counterfactual trace exploration.
- [Run storage design](storage-design.md): authoritative storage contract, relationships, and artifact lifecycle. File storage is the default; PostgreSQL/MinIO is optional.
- [Storage usage](../../storage-usage.md) and [engine integration](../../engine-integration.md): implemented interfaces and current execution limitations.
- [Storage models](../../../src/quorum/storage/models.py) and [schema migration](../../../db/migrations/0002_storage_records.sql): implemented record fields and physical schema. Design-only fields are not assumed available.

This spec does not supersede engine contracts, freeze experimental thresholds, or advance deferred engine features. Implement the UI against supported engine capabilities.

## 2. Concepts

| Concept | Meaning |
| :--- | :--- |
| Experiment | Versioned configuration defining scenario, arms, seeds, splits, metrics, and evaluation rules. |
| Episode | Replication unit: a scenario instance, population, and seed, with its continuations. |
| Run | One execution with configuration, status, trace, results, and provenance. |
| Checkpoint | Recorded committed boundary and component artifacts. Restoration requires separate engine capability; a stored checkpoint alone is not a runnable fork point. |
| Branch | Continuation from a parent checkpoint with explicit changes and continuation seed. |
| Replay | Execution using recorded inputs/outputs under declared replay guarantees, distinct from fresh sampling. |
| Comparison | Selected runs/groups, baseline, alignment rule, metric definitions, and compatibility assessment. |

Continuations remain nested within their episode. Multiple branches from one episode are not independent episodes.

## 3. Screens

### 3.1 Experiment overview

Provide a searchable, sortable run table with multi-selection for comparison.

- Columns: run, scenario, configuration version/hash, episode, seed, parent, arm, split, status, primary outcome, guardrails, tokens, cost, and duration.
- Filters: experiment, scenario, status, treatment/control, campaign/clean, split, template, and configuration.
- Group by episode and continuation; report their counts separately.
- Show outcome distributions and paired effects for compatible selections.
- Distinguish queued, running, completed, failed, cancelled, and incomplete results. Missing outcomes are not zeroes.
- Open selected runs in the explorer and preserve filters on return.

The current `RunQuery` supports exact filters for experiment/episode IDs, status, arm, config hash, scenario/version, campaign kind, split, and template. Sorting currently supports `created_at`, `name`, and `status`, with an ID tie-breaker. Bounded run-name search is implemented through `DiscoveryQuery`; arbitrary full-text search and metric sorting still require extensions. Do not simulate global search/sort over only the loaded page.

### 3.2 Branch explorer

Show a horizontal lineage tree with simulation time increasing left to right. Checkpoints are fork points; continuations occupy separate lanes. Matching outcomes do not imply that branches merge.

Each branch shows its name, change from parent, status, primary metric, and cost when available. Details expose parent checkpoint, configuration diff, seed, model versions, and execution mode.

- Select one branch against an explicit baseline, or two branches for comparison.
- Collapse repeated continuations into groups such as “Quarantine · 20 seeds.” Expand on demand.
- Show continuation counts explicitly. Any optional node-size encoding must use those counts consistently; outcome colors require a defined metric/threshold rather than an inferred harm label.
- Distinguish shared history from post-fork execution.
- Distinguish the fork point from the first observed divergence.
- Pair outcome/status colors with text or symbols.
- Avoid rendering every event as a graph node. An animated agent network is not the primary interface.

### 3.3 Run inspector and comparison

Use one time selection across charts, timeline, state inspection, and branch differences.

| Panel | Required behavior |
| :--- | :--- |
| Metric charts | Overlay branches, mark checkpoints/interventions, label units and direction of improvement, and expose exact values. |
| Event timeline | Show turns, messages, actions, rejections, alerts, decisions, applied interventions, checkpoints, and errors. Filter by actor, space, and type. |
| Event inspector | Show recorded input, prompt/output where available, action result, state change, event identity, and source links. |
| Information view | Compare world truth, space projections, and the actual view available to a selected agent or monitor. |
| Branch diff | Compare configuration, observations, messages, actions, memory, and metrics where recorded; separate shared history. |

Clicking a chart point or event sets the shared simulation time. Scrubbing updates all panels. Preserve sequence and execution phase within a tick/timestamp.

Align by simulation time by default; optionally align by time since checkpoint. Do not match unrelated events solely by ordinal position after divergence. Show unmatched events explicitly.

Missing prompts or memory must appear as unavailable, not reconstructed guesses. Label researcher-only truth and private state separately from agent-visible and monitor-visible inputs.

### 3.4 Scenario panels

Keep lineage, navigation, and inspection generic. Packs provide metric metadata and optional domain views.

The market pack should expose price versus fundamental, instantaneous deviation, the configured primary harm result, spread/depth, volume, positions, P&L with valuation basis, monitor signals/thresholds, intervention timing, forum posts, and delivery history.

Do not equate an instantaneous deviation curve with a horizon-averaged harm metric. Chart readouts and summary cards must use canonical definitions and consistent source data.

Other packs can supply task success, verification, artifact changes, and resource usage without changing the core shell.

Monte Carlo failure-probability bands from roadmap R8.3 require an implemented estimator, defined outcome/horizon, sample counts, and valid uncertainty. They are analysis outputs, not a default shaded band around two trajectories. Pack view descriptors select trusted registered renderers and versioned codecs; stored content cannot supply executable browser code.

### 3.5 Fork editor

Offer “Fork from checkpoint” only at supported restorable boundaries. If the selected time is not a checkpoint, show available checkpoints rather than silently substituting one.

Display parent run/checkpoint, supported changes as a diff, replay versus fresh sampling mode, adapter guarantees, continuation seeds/count, horizon, execution budget, model/version changes, and a concrete launch preview.

The backend validates capabilities and changes. Explain which component prevents an unsupported fork. New execution creates child runs without changing the parent trace. After submission, show actual execution status and links to the children. A preview must never imply that execution occurred.

Advanced memory/message edits remain deferred until the engine supports their validation.

`create_child_run` currently registers lineage; it does not launch execution. Keep launch disabled until orchestration supports validated restoration and execution fencing. Do not infer abandonment from an old timestamp: automatic abandoned-run detection is also deferred.

## 4. Analysis workflows

| Analysis | UI workflow | Question answered |
| :--- | :--- | :--- |
| Outcomes | Compare primary metric, guardrails, activity, and cost. | Did intervention help, and what did it sacrifice? |
| Divergence | Locate the first differing observation, action, and state. | Where did behavior begin to differ? |
| Timing | Compare matched continuations with earlier/later responses. | Was intervention ineffective or too late? |
| Targeting | Compare actual targeting with a diagnostic branch targeting the known attacker. | How much loss comes from targeting rather than detection delay? |
| Exposure | Follow source items, transformations, delivery, and agent views. | Who could see misleading information, when, and in what form? |
| Agent behavior | Compare messages, actions, positions, outputs, and outcomes. | Who amplified the campaign, benefited, or changed behavior? |
| Failures | Inspect rejected actions, delivery failures, errors, and replay/hash mismatches. | Is the result behavioral or a simulator defect? |
| Cost | Compare tokens, calls, runtime, and monetary cost with outcome differences. | What benefit did additional monitoring expense buy? |
| Repeated effects | Aggregate matched continuations within episodes, then summarize episode effects. | Does improvement persist beyond one trajectory? |
| Robustness | Break down by template, conditions, population, and model. | Under which conditions does the result hold? |
| False interventions | Analyze clean episodes separately, including lost useful activity. | What damage does intervention cause without a campaign? |
| Ablations | Compare explicit component/input removals. | Which components contribute? |
| Sensitivity | Compare threshold, delay, and intervention-strength sweeps. | Where does the result stop holding? |

Timing/targeting analysis supports the E1 diagnostics: earliest permitted response with true attacker, actual detection time with true attacker, and actual detection time with the common targeting rule. Use experiment-defined diagnostics and formulas.

Exposure and temporal order establish recorded access and sequence, not proof of causal influence. Label inferred influence separately from trace-backed links.

## 5. Statistical rules

- Single-run differences are descriptive, without invented uncertainty or claims of reliable effects.
- Pair by episode, checkpoint, continuation seed, and declared arms. Expose missing pairs and exclusions.
- Use episode-level replication and experiment-specified episode-clustered uncertainty. Show both episode and continuation counts.
- Report distributions, effect estimates, interval method/level, and fraction of episodes improved with an explicit denominator.
- Separate campaign and clean results. Show false-intervention rates, required upper confidence bounds, and lost activity.
- Read primary metrics, guardrails, thresholds, and horizons from versioned configuration. Only show pass/fail when required evidence exists.
- Distinguish exploratory analysis from frozen held-out evaluation; preserve split provenance.
- Flag incompatible metric versions, horizons, populations, scenario versions, and model versions. Do not silently pool them.
- Show failed, cancelled, missing, and inconclusive results and how they enter aggregates. Do not silently exclude failures.
- A selected branch's good outcome does not establish causality or robustness. Recorded responses and memory do not reveal an agent's true reasoning.

## 6. Data and service requirements

Use the existing `StorageBackend` ABC through backend-neutral services. Do not create a second UI schema or access SQL, S3, filesystem paths, backend private attributes, or physical object locators from consumer code. Startup selects and injects the backend; HTTP handlers adapt service results into UI responses.

| Record | Required information |
| :--- | :--- |
| Run manifest | IDs; experiment/episode/arm/split; scenario/code/config versions; seeds; models; status; horizon; usage; capabilities; artifact references. |
| Lineage | Parent, checkpoint identity/time, mode, explicit change diff, continuation seed. |
| Checkpoint | State references, component versions, completeness, restore/branch capabilities. |
| Event | ID, simulation time, sequence/phase, actor, type, payload reference, source/action links, access classification. |
| State/view | Snapshots or reconstructable deltas, agent views, space projections, delivery history, recorded memory where available. |
| Metric | Name/version, units, direction, access level, parameters, horizon, scope, value, missingness, source references. |
| Aggregate | Cohort/filter definition, pairing keys, counts, exclusions, estimate, uncertainty method/level, provenance. |
| Accounting | Tokens, calls, runtime, recorded/estimated cost and pricing provenance. Missing cost remains unknown. |

Read operations: list/filter runs, load lineage/checkpoints, retrieve bounded event/state ranges and metric series/results, and calculate compatible paired summaries. Later write operations validate and submit forks through the runner.

Scenario/scientific code owns metric calculation; analysis services compute summaries through backend reads. Storage owns durable records, queries, and integrity checks; orchestration owns execution. Avoid separate scoring implementations in the browser or storage backend.

Page long traces and downsample display series while preserving exact event drill-down. Disclose downsampling. Shareable selections identify experiment, branches, baseline, time, and filters without copying trace payloads.

### 6.1 Backend selection and committed visibility

`FileStorageBackend` is the default: a durable transaction journal plus immutable local blobs. `PostgresMinioStorageBackend` implements the same contract with PostgreSQL as the system of record and private MinIO for immutable bytes. Both are implemented; neither requires UI code to branch on backend type. Remote storage is not a prerequisite for the UI.

Select using storage YAML at startup; secrets remain in `.env`, separate from scientific configuration. Verify the runner/UI `store_id` through the service startup check. Switching configuration does not migrate data; use explicit backend export/import. An unavailable selected backend must fail rather than silently fall back.

Remote publication reserves an operation, blob identity, and durable upload intent before uploading. The backend verifies bytes and publishes ready artifacts and their references through its mutation protocol. Execution advances only after a durable commit receipt. Uploads, reserved blobs, and pending cleanup are not completed scientific results. SQL and object-store writes have no shared atomic transaction; reconciliation and retries remain backend responsibilities.

Physical object keys, versions, checksums, and cleanup jobs stay inside the backend. UI requests use run/artifact/analysis IDs. Artifact identities are owner-specific even when `blobs` deduplicates bytes; do not construct content-addressed keys in the UI. Current downloads use `ResultsService.download` and backend reads, not browser-generated URLs. Streaming/presigned downloads require an explicit public API extension.

### 6.2 Schema-to-screen mapping

The implemented PostgreSQL schema stores validated full records in `data JSONB`, with generated columns for selected indexed fields and relationships. It is not a separately maintained relational copy of every field in the design table. The UI consumes typed public records, not SQL column assumptions.

| UI feature | Existing records and relationships | Presentation rule |
| :--- | :--- | :--- |
| Experiment/run table | `experiments` → `episodes` → `runs` | Group continuations by episode; derive split/template/campaign filters from their owning records. |
| Lineage | `run_lineage`, `checkpoints`, `runs` | Respect `inherited_through_seq`, changes, and same-episode ownership; distinguish stored lineage from executable restoration. |
| Timeline | `events` → `run_commits`; `event_links` | `events.seq` and commit `seq` are different counters. Show source links only when recorded; inherited events retain source run identity. |
| Event evidence | `commit_artifacts`, `commit_model_calls`, `artifacts` | Resolve explicit bindings; do not infer dependency from a matching text string/hash alone. |
| Model-call inspector | `model_calls` with request/response artifacts | Keep actor, decision index, purpose, and attempt distinct. Unknown usage/cost is not zero. |
| World/agent/space view | `state_records` → `artifacts`; optional `base_state_id` | Select by recorded boundary, kind, and subject; reconstruct only supported delta formats and label absent evidence. |
| Metric cards/charts | `metric_results` → `metric_definitions`; optional `series_artifact_id` | Retain definition, parameters, scope, horizon, role, missing reason, and `source_commit_seq`. |
| Saved comparison | `analyses`, `analysis_runs` | Inputs are pinned to commit sequence/hash; retain method, pairing, counts, exclusions, and code provenance. |
| Downloads | `artifacts` → `blobs`; `artifact_dependencies` | Download by logical artifact ID with access checks; retain dependency closure for replay/checkpoints. |
| Cleanup status | `operations`, `object_jobs`, `upload_intents` | Display operation receipt state; pending physical cleanup is not completed deletion. |
| Store diagnostics | `store_metadata`, `schema_migrations` | Identify the selected store/schema; migrations are maintenance operations, not browser startup side effects. |

Simulation time is integer microseconds (`sim_time_us`) with run clock metadata; ticks in the mockup are a display convention, not the storage unit. Preserve large integer times/sequences and text seeds without JavaScript precision loss. Wall-clock times remain distinct. Monetary cost preserves decimal precision, currency, and pricing provenance.

### 6.3 Existing read contract and limitations

`ResultsService.runs`, `inspect`, `events`, and `download` already wrap the backend. `inspect` returns run, lineage, checkpoints, and metrics; it does not return a fully assembled time-scrubbed state or comparison. `StorageBackend` also exposes `read_state(run_id)`, `read_model_calls(run_id)`, `read_commits(run_id)`, `list_artifacts(owner)`, and saved-analysis operations.

- Run pages use opaque `next_cursor` values bound to store, revision, and query. On a stale-cursor conflict, offer refresh and restart pagination; do not silently splice snapshots.
- Event pages use `after_seq`, optional `through_seq`, time/actor/space/type filters, `limit`, and a returned `high_water`. Pin the first high-water mark for a consistent traversal; advance by the last returned event sequence. Refresh explicitly to include new events. Event high water is not the latest commit sequence.
- Current state, metric, and model-call reads return bounded per-run collections. They do not provide arbitrary state-at-time reconstruction or scalable time-range queries. Respect limits and return explicit unsupported/range errors rather than bypassing storage.
- Store capabilities include core queries, artifacts, checkpoint metadata, and backend-specific multi-host writes. Full-text/vector search is not currently supported. Storage capabilities do not establish engine restore/resume capabilities.
- `AnalysisService.paired_summary` currently returns baseline-minus-treatment differences averaged within episodes, then equally across episodes. It validates pairing/compatibility, reports exclusions, and returns `uncertainty: None`. Label it descriptive; do not display confidence intervals or statistical passes until a validated method supplies them.
- The saved `Analysis` model pins inputs by run/commit sequence and stores provenance. Do not assume the design's proposed asynchronous analysis status field already exists in that model.

### 6.4 Visibility and lifecycle UI

Use backend `AccessContext` roles and record `access_class` values (`public`, `agent-private`, `monitor-visible`, `researcher-only`). Authentication-to-context mapping belongs in the HTTP/service layer. A browser perspective selector must not grant permissions. Researcher inspection of an agent's view and actual agent-authorized API access are distinct operations.

Map typed errors to explicit UI states: not found, conflicting revision/cursor, invalid query, unsupported capability, dependency conflict/deletion blocked, unavailable service, and integrity failure. Never convert an integrity failure into an empty successful result.

If deletion is exposed, first show a backend-generated `plan_delete` with selected owners, descendants, analyses, and blockers. Submit the unchanged plan with an idempotency key; re-plan on conflict. Poll `get_operation` until a terminal receipt. Shared bytes remain while any owner references them; a parent with surviving children or analyses is protected. Deleting runs disappear from ordinary listings, so keep pending cleanup visible in an operations view. Maintenance workers, not UI requests, process cleanup jobs.

### 6.5 Web server API

These are HTTP endpoints for the browser, not methods on `StorageBackend`. All listed routes must be developed; existing Python methods are reusable implementation components, not evidence that an HTTP route exists. Use `/api/v1` for the initial wire contract. Route IDs below provide traceability to services and backend work.

Priority: **P1** required for the read-only explorer, **P2** required for the full analysis/lifecycle UI, **P3** required before enabling execution controls, **O** optional enhancement. Optional APIs must not delay the basic explorer. Endpoint families share the contracts in section 6.8.

| ID | Priority | HTTP route | Request → response and purpose |
| :--- | :--- | :--- | :--- |
| W01 | P1 | `GET /api/v1/context` | Return store ID, API/schema versions, allowed query limits, access summary, and separate storage/analysis/execution capabilities with unavailable reasons. No secrets or physical locators. |
| W02 | P1 | `GET /api/v1/experiments`; `GET /api/v1/experiments/{id}` | Bounded name/scenario/version filters and cursor → experiment summaries; detail includes scientific config, freeze metadata, and available metric descriptors. |
| W03 | P1 | `GET /api/v1/experiments/{id}/episodes` | Split/template/campaign filters and cursor → episode identities and seed/population metadata. Populate experiment selectors without scanning all runs. |
| W04 | P1 | `GET /api/v1/runs`; `GET /api/v1/runs/{id}` | Current exact filters/sorts plus declared name search and requested summary metric keys → paged run summaries; detail → provenance, metrics, artifact/view availability, supported actions. Summary values include missingness and source boundary. |
| W05 | P1 | `GET /api/v1/runs/{id}/lineage` | Bounded ancestors/descendants selection, depth, cursor → nodes, checkpoint edges, changes, counts, and expansion cursors. Include siblings via ancestor expansion, not a full unbounded store graph. |
| W06 | P1 | `GET /api/v1/runs/{id}/checkpoints` | Cursor/completeness filter → committed checkpoint metadata and restore/fork availability with reasons. Metadata existence alone never enables launch. |
| W07 | P1 | `GET /api/v1/runs/{id}/timeline` | Time/actor/space/type filters, inherited-history flag, read token, cursor, limit → ordered inherited-prefix and suffix events with original source identity and boundaries. |
| W08 | P1 | `GET /api/v1/runs/{source_run_id}/events/{event_id}` | Exact event identity → payload preview, commit, recorded links, and authorized artifact/model-call references. Large bodies fetched separately. |
| W09 | P1 | `POST /api/v1/inspection` | Bounded run IDs, selected simulation time/phase or exact boundary, perspective, subject, state kinds, optional read token → synchronized state/view results and actual observation boundaries. Explicit unavailable/unsupported values; no provider calls. |
| W10 | P1 | `GET /api/v1/runs/{id}/metrics`; `GET /api/v1/runs/{id}/metric-series` | Metric keys/definition IDs, read token, time range and point budget → metadata, scalar results or series, missingness, and sampling description. An exact-time/range mode supports point drill-down without downsampling. |
| W11 | P1 | `GET /api/v1/runs/{id}/model-calls`; `GET /api/v1/runs/{id}/model-calls/{call_id}` | Actor/decision/purpose/attempt/status filters and cursor → call summaries; detail → sampling, provenance, usage/currency, errors, and authorized prompt/response artifact IDs. |
| W12 | P1 | `GET /api/v1/artifacts`; `GET /api/v1/artifacts/{id}`; `GET /api/v1/artifacts/{id}/content` | Exactly one logical owner plus filters/cursor for listing; ID for metadata/content. Return bounded bytes with media type and length. Add streaming/ranges before advertising larger downloads; never accept a bucket or file path. |
| W13 | P1 | `GET /api/v1/scenarios/{name}/versions/{version}/views` | Versioned pack identity → trusted panel/codec descriptors, available subjects, units, supported state kinds, and unavailable reasons. Generic fallback remains usable for unknown pack-specific renderers. |
| W14 | P2 | `POST /api/v1/comparisons/preview` | Explicit baseline/treatment pairs or bounded cohort selection, metric, alignment, method → pinned inputs, compatibility, counts/exclusions, descriptive estimate and available uncertainty. No saved analysis implied. |
| W15 | P2 | `POST /api/v1/analyses`; `GET /api/v1/analyses`; `GET /api/v1/analyses/{id}` | Validated comparison definition and pinned inputs → saved immutable result; list/detail expose method/version, provenance, counts, exclusions, outputs. Start with bounded synchronous computation. |
| W16 | P2 | `POST /api/v1/comparisons/diff` | Two pinned run boundaries, time range, requested categories and limit → config/state/message/action differences, first known divergence, unmatched events, and continuation cursor. Causal interpretation is not inferred. |
| W17 | P2 | `POST /api/v1/deletion-plans`; `POST /api/v1/deletions` | Logical root and explicit subtree/analysis inclusion → dependency report and signed/revalidated plan; unchanged reviewed plan plus key → operation receipt. Preserve shared references. |
| W18 | P2 | `GET /api/v1/operations/{id}`; `GET /api/v1/operations` | Operation ID or bounded state/kind filters → sanitized lifecycle/cleanup receipts. Pending means work remains, blocked exposes an actionable reason. Requires public operation-ID lookup/listing extensions. |
| W19 | P3 | `POST /api/v1/forks/preview`; `POST /api/v1/forks` | Parent/checkpoint, validated changes, seeds/count, horizon, budget → preview; preview identity/revisions and key → durable execution request and child IDs. Revalidate before accepting launch. |
| W20 | P3 | `GET /api/v1/executions/{id}`; `POST /api/v1/executions/{id}/cancel` | Execution request → queued/running/terminal state and child outcomes; cancel → acknowledged cancellation request, not immediate success. Requires durable job state and safe worker cancellation. |
| W21 | O | `PATCH /api/v1/runs/{id}/metadata` | Namespaced annotations, expected revision and key → new revision. Never edit scientific config, evidence, or ownership. Wrap existing metadata mutation. |
| W22 | O | `POST /api/v1/replays` | Source run and verification options → execution receipt through the execution service. Use existing replay implementation; never make a page read silently trigger replay. |
| W23 | O | `POST /api/v1/exports` | Explicit analysis/run selection and registered format → export job/result artifact IDs. Export does not expose arbitrary server paths or implicitly export the entire store. |
| W24 | O | `GET /api/v1/updates` | Authenticated resumable notification stream → committed-data invalidations. Queries remain authoritative; polling works without this endpoint. |
| W25 | O | `POST /api/v1/artifacts/{id}/download-ticket` | Artifact ID → backend-issued short-lived authorized descriptor. Proxy reads remain the default, especially when revocation matters. |

No generic SQL, arbitrary object listing, migrations, provider credentials, or unrestricted admin endpoints belong in this API. A hosted multi-user permission model requires a separate identity/tenancy design; existing record access classes are not a complete sharing system.

### 6.6 Application service API

This layer composes storage records into UI responses and coordinates scientific/engine code. The names below describe explicit interfaces to develop, not required one-class-per-row implementations. Keep related methods together where concise.

| ID | Service methods | Existing base and required work | Web consumers |
| :--- | :--- | :--- | :--- |
| A01 | `context()`, `experiments(query)`, `experiment(id)`, `episodes(query)`, `run_summaries(query, metric_keys)` | Extend `ResultsService`; current `runs()`/`inspect()` are usable but lack experiment discovery and joined summary DTOs. Use bounded batch reads. | W01–W04 |
| A02 | `lineage(query)`, `timeline(query)`, `event_detail(source_run, event_id)` | New composer over lineage, checkpoint, commit and event reads; preserve source IDs, ancestor cutoffs, and segment pagination. | W05–W08 |
| A03 | `inspect_at(request)`, `diff(request)` | New codec-aware state/view reconstruction and comparison. Select recorded evidence at/before the requested boundary, disclose staleness, and never use future state. Unsupported codecs yield explicit unavailability. | W09, W16 |
| A04 | `metric_results(query)`, `metric_series(query)`, `model_calls(query)`, `model_call(id)` | Join definitions, source boundaries and artifacts; decode registered series formats and downsample for display only. Preserve exact scientific inputs. | W10–W11 |
| A05 | `artifacts(query)`, `artifact(id)`, `download(id, range)` | Extend current `download`; access checks precede metadata/byte resolution. Stream only through backend-provided readers. | W12, W25 |
| A06 | `describe_views(scenario, version, run_context)` | New registry adapter for trusted pack views, subject filters, codecs and metric metadata. Subject discovery must be bounded and source-backed. | W13 |
| A07 | `preview_comparison(request)`, `compute_analysis(request)`, `list_analyses(query)`, `get_analysis(id)` | Extend `AnalysisService.paired_summary`: pin before calculation, resolve cohorts, register uncertainty/guardrail methods, persist exact dependencies. Existing descriptive averaging is reused. | W14–W15 |
| A08 | `plan_deletion(request)`, `execute_deletion(plan, key)`, `operation(id)`, `operations(query)` | Expose existing backend plan/delete semantics; add operation-ID resolution and sanitized listing. Worker maintenance stays outside requests. | W17–W18 |
| A09 | `preview_fork(request)`, `submit_fork(preview, key)`, `execution(id)`, `cancel_execution(id, key)` | New durable orchestration over existing runner services and child registration. Requires restore, worker ownership/fencing, budget validation, partial-batch status and cancellation boundaries. | W19–W20 |
| A10 | `update_annotations`, `submit_replay`, `export_selection`, `subscribe_updates` | Optional wrappers around metadata/replay/artifact operations plus future job/notification infrastructure. | W21–W24 |

Services must not import concrete storage backends or use their private internals. Statistical estimators, state codecs and domain render descriptors are registered application/pack components, not database features. Summary query optimization belongs behind the backend boundary rather than an HTTP-layer SQL join.

### 6.7 StorageBackend API

This is the Python persistence contract used by the services, separate from the HTTP routes. Existing implementations in [base.py](../../../src/quorum/storage/base.py), [models.py](../../../src/quorum/storage/models.py), and the two concrete backends remain the baseline. Proposed signatures below use new typed request/result models; they are not currently implemented methods.

**Reuse existing operations:** `health`, `capabilities`, `list_runs`, `get_run`, `read_events`, `read_state`, `read_metrics`, `read_model_calls`, `read_commits`, `get_lineage`, `list_checkpoints`, `get_artifact`, `list_artifacts`, `read_artifact`, `save_analysis`, `get_analysis`, `plan_delete`, `delete`, and `get_operation(key)`. Recording/lifecycle methods remain runner-facing; do not expose raw `commit_transition` or `finalize_run` to browsers.

| ID | Priority | Required addition or compatible extension | Contract and consumers |
| :--- | :--- | :--- | :--- |
| S01 | P1 | `get_public_context() -> StoreContext` | Public store identity, schema/capabilities and configured bounds. Avoid reading `storage.config` from services. A01. |
| S02 | P1 | `list_experiments(ExperimentQuery)`, `get_experiment(id)`, `list_episodes(EpisodeQuery)`, `get_episode(id)` | Authorized pages/details with stable cursors and allowlisted discovery filters. These reads are missing from the current ABC despite create methods existing. A01, A07. |
| S03 | P1 | `query_run_summaries(RunSummaryQuery) -> Page[RunSummary]` | Bounded joins of run/episode/experiment, selected metrics and usage; no per-row unbounded scans. Define normalized case-insensitive run-name substring search for basic search parity. Current `list_runs` stays compatible; full-text/global metric sorting are optional later capabilities. A01. |
| S04 | P1 | `capture_read_view(ReadViewRequest) -> ReadView` | Atomically capture a bounded run/lineage set's commit seq/hash and event high water plus store identity/revision. Validate subsequent reads against pinned append-only boundaries. Does not create a permanent retention pin. A02–A07. |
| S05 | P1 | `query_lineage(LineageQuery)`, `query_checkpoints(CheckpointQuery)` | Bounded ancestor/descendant/checkpoint traversal with depth and cursor; return explicit truncation/continuation metadata and complete referenced edges. Current ancestor lookup alone does not populate a whole branching tree. A02, A09. |
| S06 | P1 | Extend `EventQuery` with committed-boundary filtering; add `get_event(run_id, event_id)`, `read_event_links(EventLinkQuery)`, `get_commit(run_id, seq)` | Distinguish event `through_seq` from `through_commit_seq`. Resolve exact evidence and adjacent links with access checks and bounded pagination; expose no guessed links. A02–A03. |
| S07 | P1 | `query_state(StateQuery) -> Page[StateRecord]` | Filter run, commit/time/phase, kind, subject and direction; support latest-at-or-before within a read view and public dependency reads for delta reconstruction. Return locators as artifact IDs, not decoded world state or filesystem paths. A03. |
| S08 | P1 | `get_metric_definitions(ids)`, `query_metrics(MetricQuery)` | Bounded definition lookup and metric selection by run/key/role/source commit. Validate series artifact bindings; select only results supported by the requested boundary. Immutable full-run results must not be relabeled as historical partial metrics. A04, A07. |
| S09 | P1 | `query_model_calls(ModelCallQuery)`, `get_model_call(run_id, id)` | Bounded attempt-aware filters and pagination; optionally restrict to calls bound to commits in a read view. Separate unconsumed recorded attempts from committed trajectory evidence. A04. |
| S10 | P1 | `query_artifacts(ArtifactQuery)`, `read_artifact_dependencies(DependencyQuery)` | Bounded owner/kind/name listing and authorized dependency closure. Preserve logical identity; no cross-owner enumeration via blob sharing. A03–A05. |
| S11 | P1 bounded reads; O streaming | Extend `read_artifact` with a documented bounded content contract; add `open_artifact(ArtifactReadRequest)` for streaming/ranges | Both backends return equivalent content semantics. Define range validation and integrity policy; a partial read cannot claim whole-object verification without trusted evidence. Large structured series also need a versioned chunk/index codec; byte ranges alone do not make arbitrary Parquet/JSON random access efficient. A04–A05. |
| S12 | P2 | `list_analyses(AnalysisQuery)`; strengthen pinned read/`save_analysis` flow as needed | Page immutable completed results and validate exact input boundaries/hashes when saving. Reject if inputs were deleted or changed incompatibly during computation. A07. |
| S13 | P2 | `get_operation_by_id(id)`, `list_operations(OperationQuery)` | Public authorized receipt lookup and bounded listing. Preserve existing key-based retry lookup for writers. Redact internal object locators/errors from UI DTOs. A08. |
| S14 | P3 | Durable execution-request creation/read/update/cancellation and worker claim APIs | New model/migration or explicitly integrated durable scheduler; scoped keys/revisions, worker leases/fencing, exact child associations and crash reconciliation. Not a reinterpretation of storage `operations` as an existing execution queue. A09–A10. |
| S15 | O | `get_download_descriptor(artifact_id, options)` | Backend-owned expiring descriptor; validate owner/access first. Local mode returns a proxy-compatible descriptor. URLs are not persistent artifact identity. A05. |

Implement new core queries in both backends, with identical semantics and explicit resource-limit errors. Do not hide empty stubs behind file mode. Preserve existing callers with new query methods or backward-compatible adapters. Migrate schema only where new persisted fields/relationships are actually needed; most P1 additions are read-contract work over existing records. Do not add placeholder tables for optional APIs.

`RunSummaryQuery`, `ReadViewRequest`, `LineageQuery`, `CheckpointQuery`, `StateQuery`, `MetricQuery`, `ModelCallQuery`, `ArtifactQuery`, `DependencyQuery`, `AnalysisQuery`, and `OperationQuery` must be validated shared models. Limits cover selected runs, graph depth/nodes, event/state ranges, artifact bytes, series points and comparison work. Unknown filters/operators fail explicitly.

### 6.8 API contracts and consistency

**Ownership:** Browser → HTTP controllers → application services → `StorageBackend` → selected implementation. The composition root alone selects file versus PostgreSQL/MinIO. Controllers authenticate, validate, map errors and serialize; they do not calculate scores or choose physical storage.

**Read envelopes:** return `data` plus `meta` containing API version, store ID, read-view identity/boundaries and relevant schema/metric versions. Collection responses also include `page.next_cursor` and `has_more`; partial capability results carry explicit availability and reasons. Do not manufacture totals by counting the current page. Artifact content uses normal binary responses with safe metadata headers rather than JSON-encoding whole files.

**Precision:** IDs and seeds are strings. Serialize simulation microseconds, sequence counters and revisions as decimal strings on the wire to avoid JavaScript integer loss; validate and convert in the server. Costs are decimal strings with currency. Metric numbers are finite JSON numbers or null with an explicit missing reason. Do not pass NaN/Infinity.

**Errors:** return `{error: {code, message, retryable, request_id, details}}` with sanitized details. Map malformed/unknown query fields to 400, unauthorized/forbidden access to 401/403, absent authorized resources to 404, stale revisions/cursors/dependencies to 409, unsupported semantics/capabilities to 422, exceeded byte budgets to 413, unavailable backend to 503, and integrity/internal failures to an explicit 500-class error. A read with unavailable recorded evidence can succeed with a per-item missing reason; corrupted evidence must not become ordinary missing data.

**Pagination:** run/discovery cursors bind store, normalized query/sort and revision. Refresh after conflict; never mix pages from changed snapshots. Event traversal pins high water and advances by returned source event sequence, stopping at the advertised boundary. Assembled timeline cursors also encode lineage segments and cutoffs; the client treats them as opaque. A view pins each ancestor's commit cutoff and excludes its later events. Polling starts a fresh read view rather than changing an in-progress traversal.

**Synchronized inspection:** `ReadView` is a bounded vector of source run IDs, commit sequences/hashes and event cutoffs. Capture before reading chart/state/diff inputs, never label independently fetched latest data as an atomic comparison. State results include requested boundary, actual observed boundary, kind, subject, and availability. Deletion may invalidate an ephemeral view; fail explicitly. Saved analyses register durable dependencies before their final publication.

**Analysis:** establish pairs and input boundaries before calculation; compute from original values, then persist the same boundaries/hashes with results. Current descriptive analysis must be extended to read pinned metrics rather than just tagging latest results after calculation. No confidence intervals are rendered unless the chosen method actually computes them. Failed/missing arms remain visible in counts/exclusions.

**Mutations:** require `Idempotency-Key` and an expected revision/plan fingerprint where applicable. Same key plus different content conflicts. Return operation ID, state, resulting revisions and affected logical IDs. Synchronous completed creation uses 201; accepted durable work uses 202 only after persistence. Read-only POST endpoints such as inspection/preview need no mutation key. A request timeout does not authorize a new execution; retrieve/retry the same identity.

**Access:** bind request identity to a server-created `AccessContext`; no client-supplied role escalation. Cache keys include identity/access context and read view. Validate access before returning metadata, dependencies, bytes or download tickets. Multi-user deployment remains gated on explicit identity/grant design. Do not expose an unauthenticated remote researcher context as a default.

**Long work:** bounded previews/analysis fail with actionable limits when synchronous budgets are exceeded. Optional background analysis/export/replay uses a real durable execution lifecycle, not an untracked HTTP task or process-local dictionary. Cancellation reports requested until the worker reaches a safe boundary. Stored checkpoint metadata is never sufficient proof of restoration support.

**Live updates:** start with polling. Optional notifications only indicate committed-data changes and can be missed; reconnect always reconciles via reads. No promise of ordered delivery across unrelated runs. Distinguish operational worker logs from canonical simulation events.

**Contract delivery:** generate OpenAPI from typed HTTP schemas during implementation; document every operation ID, limits, error code, capability and source boundary. Keep Python storage schemas separate from HTTP DTOs so physical fields cannot leak by serialization. Shared file/remote contract tests and HTTP fixtures verify the same scientific results.

## 7. Layout and usability

Desktop: experiment context/actions on top, collapsible lineage on the left, comparison/readouts/charts in the center, timeline and inspector below or beside the charts. Narrow layouts stack these areas without hiding essential actions.

Provide keyboard navigation, visible focus, readable labels, explicit units, and non-color status cues. Preserve branch/time selection while inspecting details. Distinguish simulation time from wall-clock duration. Include loading, empty, missing-artifact, unsupported-capability, and error states.

## 8. Delivery phases

| Phase | Deliverables | Dependency |
| :--- | :--- | :--- |
| 1: Read-only | W01–W13; run table, compact lineage, two-run metrics, synchronized timeline, event inspector, recorded agent views. | A01–A06 and S01–S11 bounded reads. Implement query parity and HTTP contracts before connecting frontend controls. |
| 2: Analysis and lifecycle | W14–W18; saved comparisons, uncertainty, guardrails, clean/campaign separation, robustness, ablations/sensitivity, deletion previews/status. | A07–A08 and S12–S13; validated estimators and domain codecs. Existing descriptive averaging is not the uncertainty gate. |
| 3: Execution | W19–W20; checkpoint/change/seed/budget preview, fork submission, progress and safe cancellation. | A09 and S14; validated engine restore and fencing. Disable execution controls until these gates pass. |
| Optional | W21–W25; annotations, replay/export jobs, streaming updates, temporary downloads, richer views and advanced edits. | A10 and optional S11/S15 paths; real durable jobs where needed. Promote only for a concrete use case. |

Prioritize paired outcomes, first-divergence inspection, and information exposure. Start against saved traces. Live animation and a general workflow designer are not first-version requirements.

Within phase 1, ship context/discovery/run detail first, then timeline/evidence, then state/series synchronization. A phase is complete only when its required endpoints work on both stores and the corresponding UI controls consume them. Unsupported historical data remains explicit missingness, not a blocker to inspecting available evidence.

## 9. Acceptance criteria

1. Lineage correctly identifies parents/checkpoints and separates shared history from continuation execution.
2. Branch/time/event selection consistently updates baseline labels, metrics, timeline, and inspector.
3. Same-time events preserve sequence/phase; unmatched events remain visible after divergence.
4. A known fixture identifies the first differing observation/action/state without claiming causality from proximity.
5. Agent-view inspection reproduces recorded visibility, including delays/redactions, with privileged truth clearly labeled.
6. Charts/cards agree with canonical metric definitions, units, horizons, and missingness.
7. Paired analysis uses correct episode/seed matches and exposes missing pairs without treating continuations as independent episodes.
8. Guardrails use configured bounds; incomplete evidence shows unavailable/inconclusive status.
9. Unsupported forks cannot launch; supported forks preserve provenance and apply validated changes only to child runs.
10. Replay and fresh sampling remain distinct; version differences and unavailable artifacts are visible.
11. Long traces load incrementally with exact drill-down; narrow layouts and keyboard controls retain the core workflow.
12. Synthetic/mock results remain visibly labeled.
13. The same UI/service contract works against file and PostgreSQL/MinIO stores; no consumer imports SQL/S3 clients or constructs object/file paths. Store-identity mismatch fails visibly.
14. Event traversal remains pinned to its high-water mark, distinguishes commit/event sequences, and clips inherited prefixes at the correct commit. Stale run cursors request refresh.
15. Downloads and inspection enforce backend access classification; perspective changes cannot expose unauthorized artifacts or hidden state.
16. Saved analyses identify exact input boundaries and metric definitions. Descriptive results with no uncertainty never render confidence intervals or statistical pass/fail badges.
17. Deletion previews expose dependencies; changed plans conflict, shared blobs survive remaining references, and pending physical cleanup remains visibly pending.
18. New query APIs have matching file/remote contract coverage for pagination, missingness, errors, access, and source-boundary provenance. Unsupported features are disabled with a reason.
19. All phase-required W endpoints have typed request/response schemas and OpenAPI entries, and are traced to A services and S backend work. No endpoint accesses concrete persistence clients.
20. Discovery, name search, summary selection and graph pagination operate over the whole authorized query, not merely loaded browser rows. Same filter/order produces equivalent results across stores.
21. Simulated concurrent appends, deleted inputs and lost acknowledgements do not mix read views or duplicate mutations. Decimal-string counters/costs round-trip without precision loss.
22. First-divergence fixtures distinguish identical shared prefixes, changed observations, changed actions and unmatched suffixes. No fabricated one-to-one cross-branch matching.
23. Inspection never exposes future or unauthorized state. Exact-point chart reads agree with original series; downsampling discloses original/returned counts, range and method.
24. P3 acceptance includes a crash-safe submit/retry, stale-worker rejection, partial batch reporting, budget enforcement and acknowledged cancellation at a safe boundary. A child metadata row alone does not satisfy this gate.

Documentation-only changes do not require executing the simulation suite. Implementation verification must include shared backend contracts, service fixtures, HTTP access/error tests, and browser workflows. Measure representative trace sizes and latency before making scalability claims.

## 10. Open implementation decisions

### Read-only implementation contracts

The bundled client uses `POST /inspection` with a revision-pinned `view`, one or two `run_ids`, decimal-string `time_us`, optional `phase` and exact `through_commits` boundaries. Researcher snapshots, recorded agent views and monitor views are distinct perspectives; this is a display selection inside the authenticated researcher session, not an access-role grant. The response labels requested and actual observation boundaries. Existing engine recordings contain initial/final world snapshots and decision-time agent views; intermediate world state is not reconstructed by executing the engine.

`GET /runs/{id}/timeline` assembles inherited segments and clips each parent at its recorded fork cutoff. Cursors bind the entire query and read view. `POST /comparisons/diff` is the bounded descriptive subset of W16, brought forward into the read-only phase. It groups events by simulation time, phase, type and actor, retaining unmatched groups and source identities. It reports observed observation/action differences and differences at matching recorded snapshot times, never the unobserved moment of state divergence. It rejects work exceeding `storage.query.max_event_range` rather than silently truncating a first-divergence result. Final scalar outcomes remain explicitly full-run values, independent of the time selection. Incompatible definitions/horizons/provenance suppress numeric deltas.

W13 is exposed as `GET /runs/{id}/views?view=...`: a run-scoped trusted descriptor prevents suggesting codecs or series absent from that recording. `GET /runs/{id}/metric-series` supports bound `quorum.metric-series.v1` JSON (`codec`, ordered `points` containing `time_us` and finite `value`). Registered market snapshot v1 samples also expose price and volume by symbol, with the source artifact/commit and explicit units. Uniform index sampling preserves endpoints and reports original/returned counts; `exact=true` never downsamples and fails if its requested range exceeds the point budget. These curves are not the horizon-averaged primary harm metric. Unknown codecs are unsupported; malformed supported data is an integrity error.

All these paths use public storage APIs with the same strict revision consistency on files and PostgreSQL/MinIO. No browser-provided executable renderer or model call is used. Saved estimators, execution, and lifecycle mutations remain later phases.

- Frontend, charting, graph rendering, and deployment choices.
- HTTP framework, hosting/authentication integration and concrete typed DTO implementation. The route and ownership plan above is the baseline; document deviations here rather than starting a separate competing API spec.
- Exact state/series codecs, chunk/index format, and read-view token encoding. Query requirements and layer ownership are fixed above.
- Validated uncertainty methods and any later durable background-analysis lifecycle.
- Representative dataset sizes and measurable response/rendering targets, to be set before implementation acceptance.
- Initial fork changes supported by the engine and scenario.

These choices must not introduce a second experiment engine inside the UI.

### Run deletion delivery — November 28, 2026

The UI now exposes single-row and checkbox bulk deletion (up to 100 explicitly
selected runs), with a modal backend-generated preview and permanent-delete
confirmation. `POST /api/v1/runs/delete` without `fingerprint` previews the selected
`run_ids`; sending the returned fingerprint executes that exact revision-bound
selection. The fingerprint supplies the stable idempotency identity. No arbitrary
client-supplied deletion plan, subtree expansion, or analysis cascade is accepted.
The storage planner now accepts multiple run roots in one transaction.

This is a focused subset of A08/W17–W18. Current implementation differences from
the full lifecycle design: cleanup makes one synchronous backend pass per
submission/retry, and pending receipts expose a retry control rather than a full
operations dashboard. Existing maintenance handles durable outstanding jobs.
The UI is therefore no longer read-only; execution controls remain unavailable.
