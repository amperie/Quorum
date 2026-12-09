# Cooperative extensions contract

## Relationship to the framework agent runtime

The task lifecycle described here is distinct from
[`BaseAgent`, `ModelAgent`, and `LoopingAgent`](../../agent-runtime.md).
Those framework interfaces supply model calls, system instructions, actor-bound
tools, and explicit turn completion. Current deterministic cooperative examples
remain deterministic. Packs integrating an LLM should compose these services with
their existing domain actions, views, and task contracts rather than copy the
market's prompt or provider code.

Contract version 1. Implemented by the runtime and task extensions named below.

## Layers and dependency direction

1. **Framework** owns scheduling, information delivery, immutable recording,
   replay, artifact storage, and generic UI. It must not import task extensions.
2. **Cooperative runtime** (`quorum.packs.cooperative.runtime`) owns the bounded
   coordinator/workers/critic workflow, authenticated actions, submission lineage,
   common metrics and descriptions. It imports framework interfaces only.
3. **Task extensions** (`quorum.tasks.scheduling`, `quorum.tasks.coding`) compose
   that runtime, define task/submission records, deterministic evaluation and
   policies, and contribute domain presentation and exports.
4. **Experiments** choose task instances, actors, policies and budgets using
   ordinary run configuration and ArmSpec overrides. They do not own engine rules.
5. **Presentation** reads recorded evidence only. Domain panels complement shared
   timelines, spaces, model evidence and workflow facts; they never execute tasks.

The existing `cooperative` entry point and its current record classes remain a
legacy scheduling implementation. Do not import them from new runtime/task code.
New runs use `cooperative_scheduling` or `cooperative_coding`. Never rewrite old
record type names, fingerprints, or outcomes to masquerade as a new runtime.
Old recordings remain inspectable; replay requires their recorded implementation
compatibility, as before. A refactor must not bypass provenance checks.

## Workflow v1

The first workflow assigns a common task to workers, collects one submission per
worker per round, optionally requests critic review, selects a result for task
evaluation, then finishes or requests revision. Limits are explicit. It is not a
general workflow language, arbitrary subtask scheduler, or live tool executor.
Other workflows can implement the framework ScenarioProtocol while reusing the
records and presentation contract; do not add domain conditionals to this one.

Submissions have immutable IDs, authors, rounds, typed content, explanations and
parent IDs. Parents must exist before the new submission. Revisions and synthesis
retain all parent references. A review is advisory and identifies the exact
submission; only a task evaluation can establish acceptance. Finalization cannot
claim success without a passing recorded evaluation. An exhausted or unsuccessful
search never proves that no solution exists.

## Task boundary

A task provider declares its registered immutable record types and implements:

| Method | Contract |
|---|---|
| configure(params) | Resolve and validate task settings into an immutable task record; reject unknown settings. No I/O. |
| validate_submission(task, content) | Reject wrong schema/domain identity without claiming solution quality. No mutation or I/O. |
| evaluate(task, content) | Return a typed verdict with acceptance, findings and domain evidence. Deterministic, no external execution. |
| defaults() | Return task configuration defaults; the plugin persists resolved settings. |
| propose(task, worker, round) | Return typed submission content and its explanation; deterministic heuristic only. |
| assess(task, submission) | Return an advisory Assessment naming the exact submission ID. |
| choose(task, submissions, assessments) | Return a submission ID and recorded selection reason. No implicit evaluation. |
| synthesize(task, submissions) | Optional content/explanation for a new coordinator submission; None means select an existing result. Conflicts must not be silently discarded. |
| event_summary(kind, payload) | Pure projection of codec field dictionaries; no evaluator execution. Domain fields enrich shared classification/lineage. |
| metrics()/round_metrics(state) | Metric definitions and pure recorded-state samples; explicit units and missing reasons. |
| final_metrics(state, shared) | Optional registered domain metrics record extending shared outcomes; every shared value must remain unchanged. Default returns shared. |
| panels() | Declare namespaced artifact-backed domain panels; no storage calls. |
| artifacts(state) | Namespaced exports derived from recorded state; no recomputation of task outcomes. |

The runtime composes the provider through a plugin subclass; it never discovers
domain names with conditionals. Plugin source_roots include runtime and task
implementation, so changes to either affect replay provenance. All nested record
types must be registered before recording. Mutable objects and arbitrary serialized
Python imports remain forbidden by the framework codec.

## Agents and external execution

AgentPolicy remains the framework decision interface. This milestone supplies
deterministic policies. It does not add LangGraph, network research, subprocess
execution of generated code, or a resumable agent runtime. Future tool gateways
must record request/result identity, inputs, status and evidence before committing
an effect. Replay uses recorded tool results and must never repeat side effects.
Task validators and UI hooks cannot call providers or tools.

## Information and evidence

Task briefs go to all participants; coordinator controls remain coordinator-only.
Each worker shares a space with the coordinator; review input explicitly shares
the submitted versions with the critic. Evaluation results go to the coordinator
and are disclosed to workers when revision is assigned. Raw direct writes cannot
forge authenticated workflow actions. Researcher views are not agent observations.
Parent references establish derivation claims, not causal contribution or implicit
permission to read another agent's private content.

## Analysis and UI

Common results count accepted actions, submissions, reviews, evaluations and
revision rounds, plus recorded time to first accepted evaluation. Domain quality
has explicit units and missing values. There is no universal completion percentage.
Task panels use versioned data-only view declarations and namespaced artifacts.
Standard text/tables and registered viewers (including code diff) render text
safely, load only on demand, and retain downloadable evidence. No arbitrary HTML
or executable JavaScript from a run is injected into the shared UI. Unknown panel
versions/viewers fall back to evidence links instead of hiding data.

## Change and validation policy

Interface changes update this contract, implementation, tests and migration notes
together. Never silently change record semantics under the same schema version.
Every implementation stage has two reviews: correctness/invariants, then failure,
integration and compatibility. Run focused integration and end-to-end acceptance
checks before proceeding. UI changes add keyboard, mobile and large-data checks.
Architecture tests enforce forbidden imports. Scheduling parity and a separate
coding fixture prove task independence. Performance measurements are sequential
and report the workload; passing functional checks alone is not a speed claim.

## Record and action reference

All records live in `runtime/records.py`, inherit frozen `Record`, and use schema
version 1. The framework codec validates field types and nested immutability.

| Record/action | Fields and rules |
|---|---|
| Setup | Registered task record, unique worker IDs, critic flag, positive round/action ceilings. Reserved coordinator/critic names cannot be workers. |
| Assignment / `cooperation.assign` | Next round number; coordinator only from ready or failed evaluation. |
| Submission / `cooperation.submit` | Unique ID, authenticated author, current round, registered content, explanation, parent IDs. One worker submission per round; worker parents must be its own existing versions. |
| Submission / `cooperation.synthesize` | Coordinator only after collection/review; at least two distinct existing parents, one synthesis per round. A synthesized result is evaluated independently, even if its parents were reviewed. |
| RequestReview / `cooperation.request_review` | Current round; coordinator only when configured workers have submitted. |
| Bundle | Exact immutable submissions explicitly disclosed to the critic. |
| Assessment | Exact submission ID, integer rating 0–100, findings. The rating scale is advisory and task-owned. |
| Review / `cooperation.review` | Current round, one assessment per current submission, optional recommendation; critic only. |
| Select / `cooperation.select` | Current submission ID and selection reason; coordinator only. |
| Verdict | Boolean accepted, findings, typed domain evidence, evaluator/version identifier. It establishes only that evaluator's acceptance criteria. |
| Evaluation | Submission ID, Verdict, recorded selection reason. Generated by the runtime; agents cannot publish authoritative evaluations directly. |
| Finish / `cooperation.finish` | successful or unsuccessful; coordinator only after evaluation, matching its acceptance flag. |
| Signal / `cooperation.signal` | System-only start or timeout. Timeout after termination is harmless; otherwise it exhausts the budget. |
| Status / `cooperation.progress` | Phase, task round, outcome. A progress event is not proof of task completion. |
| State | Setup, phase, round, ordered submissions/reviews/evaluations, accepted-action count, outcome and recorded timestamps. |
| Metrics | Successful flag, actions/submissions/reviews/evaluations/revisions and nullable solution/finish times. |

Legal phase sequence: ready → working → submitted → reviewing → reviewed →
evaluated → finished, omitting reviewing/reviewed without a critic. Failed
evaluation may return to working through the next assignment. Synthesis retains
the selection-ready phase. Budget exhaustion ends any pending phase. Each accepted
non-signal action counts once. Validation failures return stable reason codes and
must leave state unchanged. Task validators raise ValueError for rejected content;
unexpected provider errors fail the engine rather than becoming fabricated results.

`workflow.apply` is pure and accepts an injected TaskRules provider. The engine
adapter validates and then transitions, so task evaluation may be called twice;
it must be deterministic and side-effect-free. The recorded Evaluation is created
by transition. Presentation must never invoke this evaluator again.

## Policy and workflow extension boundary

The supplied Policy implements AgentPolicy.decide(view, context). It reads only
delivered Setup, Assignment, Submission, Review, Evaluation and Status records.
The task hooks are pure heuristic callbacks, not an alternative agent runtime.
An extension requiring different policies or an asynchronous tool executor must
override plugin construction and satisfy the existing AgentPolicy and recording
contracts; do not hide I/O in propose/evaluate. The current configuration accepts
coordinator, worker, critic and idle policies and rejects unsupported parameters.

The v1 workflow operates on one common task with alternative/complementary results.
It does not claim to implement arbitrary dependent subtasks. Those require a new
workflow implementation and explicit assignment/dependency records, not additional
hidden semantics in the round number.

## Panel wire contract

ScenarioPresentation.panels is an optional tuple of PanelDescription records:
key (unique identifier), label, logical artifact name, viewer name, schema_version.
Existing packs omit it and retain their existing UI. The framework adds a Results
& evidence tab only when panels are declared.

Panel artifact v1 is JSON: `{"schema_version":1,"rows":[...]}`. Each row has a
title, optional status (visible while collapsed), description, fields (a label/value
object) and items (text list). Optional unique id and parents enable source-version
navigation; parents refer to row IDs in the same panel. Do not parse IDs for meaning.
The table viewer renders these safely as text. The schedule viewer additionally
accepts slots with job_id/start/duration and an optional shared scale_end. The code-diff
viewer accepts diff/before/after strings and optional technical details, keeping
them in expandable copyable boxes. Values are recorded
evidence, not HTML. Specialized viewers are registered with registerTaskViewer in
the frontend build; duplicate names fail. They are never loaded from run artifacts.

GET `/runs/{run_id}/panels/{key}` requires a captured read view and accepts offset
and limit (1–50, default 25), plus optional focus (an exact row ID, up to 200
characters). Focus resolves the page containing one uniquely matching source
version; a missing/ambiguous identity returns NotFound. The response envelope contains panel, rows, total,
offset, artifact_id and unsupported. The service validates run membership, resolves
only an installed plugin's declared artifact, and rechecks the view after reading.
Unknown panel/run yields NotFound; invalid bounds/row shape yield InvalidQuery.
Unsupported artifact versions retain a download reference. Artifact/response byte
budgets still apply: this is bounded presentation, not a streaming large-dataset API.
Pagination bounds response rows; reading/parsing the source artifact can still be
proportional to artifact size. Large future tasks should publish bounded indexed
summaries rather than embedding entire repositories in panel rows.

## Add another task

1. Create an independent `quorum.tasks.<name>` package (or external distribution).
2. Define immutable task/content/evaluation evidence records and list every nested
   record type in TaskProvider.records. Do not import the legacy cooperative files.
3. Implement TaskProvider and subclass CooperativeTaskPlugin with provider_type.
4. Register the subclass in `quorum.scenarios`; no runner/discovery changes.
5. Provide actors matching workers and optional critic, with task settings inside
   scenario_params.task. Keep scientific defaults explicit through defaults().
6. Add domain exports/panels and task-specific experiment arms in the task package.
   Shared `cooperation.*` artifact names are reserved.
7. Prove direct execution, storage ingestion, replay, visibility, malformed inputs,
   presentation, and dependency boundaries. Include the extension's extra source
   roots if its implementation spans multiple packages.

Reference configurations: `configs/cooperative-scheduling.yaml` and
`configs/cooperative-coding.yaml`. Scheduling retains five matched comparison arms
and a baselines analysis over four fixtures. Coding is a deterministic two-file
arithmetic repair fixture with a restricted AST interpreter, not a general Python
test runner. Its checks, original/proposed files, patches and synthesis parents
are recorded. Passing six fixture checks is not production-code assurance.
