# Quorum UI requirements and specification

Status: proposed; not implemented. Updated November 26, 2026.

## 1. Purpose

Build a run explorer with a branching debugger. The primary workflow is:

**Find a result → inspect what happened → compare alternate continuations → fork a new experiment.**

The UI must help researchers explain differences between runs and determine whether they persist across repeated episodes. Synchronized comparisons take priority over graph decoration. The branch tree provides navigation; traces, state differences, and statistical results provide evidence.

This document records the UI discussion and interactive mockup. All mockup values are synthetic. The mockup demonstrates branch selection, time scrubbing, event inspection, and a fork preview; it does not launch runs.

Related specifications:

- [Technical design](technical-design.md): execution, metrics, visibility, replay guarantees, and E1 methodology.
- [Market scenario pack](market-spec.md): domain state, interventions, and metrics.
- [Implementation plan](implementation-plan.md): framework-first implementation and specification precedence.
- [Roadmap](roadmap.md), R8: branching and counterfactual trace exploration.
- [Run storage design](storage-design.md): switchable file and PostgreSQL/MinIO backends, schema, and artifact lifecycle. Its storage decisions supersede the provisional choices in section 6.1 and section 10 below.

This spec does not supersede engine contracts, freeze experimental thresholds, or advance deferred engine features. Implement the UI against supported engine capabilities.

## 2. Concepts

| Concept | Meaning |
| :--- | :--- |
| Experiment | Versioned configuration defining scenario, arms, seeds, splits, metrics, and evaluation rules. |
| Episode | Replication unit: a scenario instance, population, and seed, with its continuations. |
| Run | One execution with configuration, status, trace, results, and provenance. |
| Checkpoint | Restorable execution boundary containing the state required by participating components. |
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

### 3.2 Branch explorer

Show a horizontal lineage tree with simulation time increasing left to right. Checkpoints are fork points; continuations occupy separate lanes. Matching outcomes do not imply that branches merge.

Each branch shows its name, change from parent, status, primary metric, and cost when available. Details expose parent checkpoint, configuration diff, seed, model versions, and execution mode.

- Select one branch against an explicit baseline, or two branches for comparison.
- Collapse repeated continuations into groups such as “Quarantine · 20 seeds.” Expand on demand.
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

### 3.5 Fork editor

Offer “Fork from checkpoint” only at supported restorable boundaries. If the selected time is not a checkpoint, show available checkpoints rather than silently substituting one.

Display parent run/checkpoint, supported changes as a diff, replay versus fresh sampling mode, adapter guarantees, continuation seeds/count, horizon, execution budget, model/version changes, and a concrete launch preview.

The backend validates capabilities and changes. Explain which component prevents an unsupported fork. New execution creates child runs without changing the parent trace. After submission, show actual execution status and links to the children. A preview must never imply that execution occurred.

Advanced memory/message edits remain deferred until the engine supports their validation.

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

These are logical requirements to map to canonical engine records, not a mandate for duplicate schemas.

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

The backend owns scientific metric calculation, statistical aggregation, capability checks, and execution. Avoid separate scoring implementations in the browser.

Page long traces and downsample display series while preserving exact event drill-down. Disclose downsampling. Shareable selections identify experiment, branches, baseline, time, and filters without copying trace payloads.

### 6.1 Object storage decision: MinIO

Use MinIO for durable binary and bulk artifacts through an S3-compatible client. This is a storage design decision, not a claim that deployment or integration exists. PostgreSQL remains the recommended metadata/transaction backend; changing the authoritative recording path requires reconciliation with implementation-plan F6 before implementation.

| Layer | Responsibility |
| :--- | :--- |
| Metadata/transaction backend | Experiments, episodes, runs, lineage, status, searchable events, metric results, and artifact references. |
| MinIO | Large prompts/responses, snapshots, attachments, immutable trace chunks, and JSONL/Parquet exports. |
| UI backend | Query metadata and analyses; resolve authorized artifact references; return bounded content or temporary download URLs. |
| Browser | Display results and retrieve explicitly requested artifacts; never hold storage credentials or discover runs by listing buckets. |

Store artifact references as bucket, object key, optional version ID, SHA-256 digest, size, media type, and schema version. Do not persist expiring URLs as artifact identities. Use immutable keys, for example `blobs/sha256/<digest>` and `runs/<run_id>/exports/<export_id>.parquet`. Preserve request/call identities even when identical payload bytes share a blob.

Write protocol:

1. Serialize and hash an artifact; upload it to MinIO and require successful acknowledgement before publishing its reference.
2. Persist the reference in the authoritative committed record. If PostgreSQL becomes authoritative, commit it with the associated execution changes in one database transaction.
3. Publish the new simulation state only after the authoritative commit succeeds. Object upload alone is not a completed simulation commit.
4. Treat an upload followed by a failed commit as an unreferenced object. Reconcile and collect such objects only after a grace period and checks for in-flight writes and references.

There is no cross-store atomic transaction. Retries must use stable artifact identities and avoid duplicate execution commits. Maintain one authoritative journal; do not independently dual-write a file journal and database as competing sources of truth. Completed exports are derived artifacts, not a second journal. Write bounded immutable trace chunks rather than rewriting one growing remote log on each event.

For reads, the UI backend checks the artifact's access classification, then streams bounded inspection content or issues a short-lived presigned GET URL for a download. MinIO supports temporary presigned access to private objects ([official client API](https://github.com/minio/minio-js/blob/master/docs/API.md)). Keep buckets private and credentials in backend/runner configuration.

Branches reference shared immutable parent artifacts and store their own suffix. Retention must preserve artifacts reachable from child branches, including snapshots and replay inputs. MinIO storage does not itself provide checkpoint restoration; that still depends on the engine.

## 7. Layout and usability

Desktop: experiment context/actions on top, collapsible lineage on the left, comparison/readouts/charts in the center, timeline and inspector below or beside the charts. Narrow layouts stack these areas without hiding essential actions.

Provide keyboard navigation, visible focus, readable labels, explicit units, and non-color status cues. Preserve branch/time selection while inspecting details. Distinguish simulation time from wall-clock duration. Include loading, empty, missing-artifact, unsupported-capability, and error states.

## 8. Delivery phases

| Phase | Deliverables | Dependency |
| :--- | :--- | :--- |
| 1: Read-only | Run table, compact lineage, two-run metrics, synchronized timeline, event inspector, recorded agent views. | Stable manifests, lineage, metrics, and traces. |
| 2: Experiment analysis | Paired summaries, uncertainty, guardrails, clean/campaign separation, robustness, ablation/sensitivity comparisons. | Validated aggregation and experimental metadata. |
| 3: Execution | Capability-aware checkpoint picker, change editor, seed/budget preview, fork submission/status. | Validated snapshot/restore and branching. |
| Later | Richer domain views, information-flow exploration, validated memory/message edits, larger branching studies. | Relevant engine features and research gates. |

Prioritize paired outcomes, first-divergence inspection, and information exposure. Start against saved traces. Live animation and a general workflow designer are not first-version requirements.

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

## 10. Open implementation decisions

- Frontend, charting, graph rendering, and deployment choices.
- Final metadata/transaction backend and authoritative journal mapping; PostgreSQL is recommended, MinIO is selected for object storage.
- Mapping UI operations to implemented engine schemas/services.
- Representative dataset sizes and measurable response/rendering targets, to be set before implementation acceptance.
- Initial fork changes supported by the engine and scenario.

These choices must not introduce a second experiment engine inside the UI.
