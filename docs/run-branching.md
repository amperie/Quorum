# Branching recorded runs

## Framework agents and tools

Checkpoint creation/restoration and branch replay use recorded tool outcomes for
the replayed prefix. A new branch executes its continuation's tools and LLM calls
under its remaining configured budgets, then records those new outcomes. Merely
inspecting or replaying a branch does not call providers or tool handlers.

Branches retain the recorded scenario configuration and code-compatibility
requirements; they are not a migration mechanism for adding new descriptions or
looping-agent configuration to an old run. Start a new run for those changes.
See [agent-runtime replay](agent-runtime.md#evidence-and-replay).

Open a compatible recorded run and expand **Branch this run**. Choose the
zero-based decision round, continuation seeds, an unchanged baseline, and the
alternatives. Review the exact changes and aggregate model limits before launch.
Live model calls require the explicit checkbox. The UI reports each child and
allows cancellation between committed steps; it cannot undo an in-flight provider
request. Use **Compare branches** for timelines, chart overlays, intervention
provenance and jumps to first recorded observation/action/state/measurement
differences. Chart visibility controls do not change recorded measurements.

The fork precedes all events at the selected round's timestamp. Information is
published in CONTROL and follows the configured spaces, routes, delivery delays
and moderation. A route delay may make information arrive after that decision.
Only system-writable spaces accept researcher publication. Publication, delivery,
and use are different: scripted policies may ignore text, and model policies must
include delivered information in their prompts. Market/toy model views include
it; E1 explicitly includes delivered injected text as additional information.

A decision override replaces one actor's policy proposals for one round and skips
that policy call. The action still passes ordinary scenario validation and can
be rejected. `core.decision_override` records the imposed proposal; subsequent
action outcomes record acceptance or rejection. The HTTP/API specification can
contain up to 32 ordered interventions, including future rounds; the form exposes
one intervention per alternative at the fork round.

## Execution and reproducibility

Children are ordinary runs with immutable lineage and separate recordings. The
original horizon, scenario configuration and episode remain fixed. Continuation
seeds change post-fork named decision streams; they do not regenerate initial
world state or already scheduled exogenous events. Matching seeds does not make
live model responses deterministic.

Children preserve logical simulation IDs, including order and model-request IDs,
so unchanged continuations do not introduce identity differences into agent
observations. Stored event and model rows are independently scoped to each child.

Checkpoint restoration replays the committed prefix with recorded responses,
verifies every commit and the checkpoint hash, then switches to the continuation.
It never dispatches provider calls during restoration. This reconstructs mutable
policy/observer state without pickling executable Python objects. Nested
checkpoints reference their parent capsule and store only their own segment.
Restore cost grows with the inherited history; direct snapshot hydration is not
implemented. Maximum ancestry depth is 16, and comparison read views include
ancestors within the storage backend's selected-run limit (normally 20).

Code, dependencies, configuration and pack provenance must match the recording.
Old recordings made under different source revisions are not silently migrated.
Third-party packs must opt into `ScenarioPlugin.replay_checkpoints`, guarantee
deterministic offline replay, and implement `branch_namespace` to rebind any
policy/observer-owned logical namespace. The bundled Toy, Market and E1 packs opt in.

Model and event limits cover the entire trajectory, including inherited usage.
The launch ceiling bounds the sum of remaining per-child model limits. Cost
reporting on the child contains newly executed calls; inherited evidence belongs
to ancestors. Cancellation records a final cancelled trajectory, which supports
exact replay. A failed or cancelled child does not stop siblings.

The web worker runs bounded local jobs, not Ray jobs. Job polling state is local
to the server process; runs and ancestry are durable. Server shutdown requests
cancellation. After an abrupt process exit, inspect/recover raw recordings using
the existing storage recovery workflow; jobs are not automatically resumed.
Retrying the same launch key does not execute an existing child again. Parent
deletion is blocked while retained descendants depend on it. Bundle export/import
preserves the family and its checkpoint dependencies.

## Repeated comparisons

Enter comma-separated continuation seeds to run each alternative for each seed.
Choose a baseline and outcome in the comparison and select **Summarize matched
continuations**. Pairs match checkpoint and continuation seed; the direction is
treatment minus baseline. Failed, cancelled, absent and missing-outcome pairs are
explicit exclusions. The summary shows within-checkpoint variability and weights
checkpoints equally when computing an overall mean. It rejects incompatible
configurations, metric definitions, duplicate pairs and conflicting named arms.
Checkpoints can share history: neither checkpoint count nor continuation count
establishes independent observations. No confidence interval or causal claim is
implied by these descriptive summaries.

## Service and HTTP entry points

- `BranchingService.checkpoint(run_id, round_index)` verifies a finalized recording
  and registers a historical decision-boundary checkpoint.
- `BranchingService.launch(parent_id, checkpoint_id, spec, key)` creates/reuses a
  child; `spec` has `name`, `seed`, and an `interventions` list.
- `GET /api/v1/runs/{id}/branch-options` exposes supported rounds, actions, spaces,
  budgets and ancestry.
- `POST /api/v1/branches` validates the entire bounded launch before dispatch.
- `GET /api/v1/branches/{key}` and `POST /api/v1/branches/{key}/cancel/{run_id}`
  inspect/cancel local jobs.
- `POST /api/v1/branch-summary` computes the matched descriptive readout.

This release branches finalized recordings, including cancelled prefixes.
It does not add a live pause-at-round control to an already running job, arbitrary
state editing, policy replacement, branch merging, or automatic tree exploration.

Validation evidence is tracked in [implementation progress](run-branching-progress.md).

## Recording size

New recordings share immutable codec records by content hash across commit bodies,
event indexes and runs. Commits reference their indexed events instead of storing
another event copy. Raw recovery streams define shared records once and reference
them afterward. Public reads reconstruct the original values, preserving logical
checksums, agent-visible history and exact replay.

Artifacts of at least 64 KiB are compressed before writing to either file storage
or MinIO. Canonical JSON artifacts also use shared-record references when smaller.
Stored byte counts are separate from original byte counts; downloads verify and
return original bytes. Bundle exports use compression and retain shared records.
Deleting a run reclaims only records no remaining run needs.

PostgreSQL deployments must apply `0003_record_payloads` through the existing
migration workflow before using the new writer. Legacy inline records and
uncompressed blobs remain readable; existing artifacts are not rewritten in place.
New reference encodings require the updated reader; upgrade workers and the UI
together.
