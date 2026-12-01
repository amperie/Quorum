# Information-space specification review

Date: 2026-11-30. Scope: all thirteen specifications under `docs/specs/`, plus
their index. Documentation changes only; existing uncommitted implementation work
was preserved. No feature implementation, paid calls, or new runtime acceptance
is claimed.

## Coverage and corrections

| Specification | Finding and correction |
|---|---|
| [Agent API](../specs/contracts/agent-api.md) | Added source/channel declarations, delivered-view boundaries, legacy bypass checks, explicit write validation, and intervention authority |
| [Pack authoring](../specs/contracts/creating-a-pack.md) | Added a required information-design matrix and negative visibility/write tests for all relevant features |
| [Information spaces](../specs/contracts/information-spaces.md) | Clarified derived-memory scope; replaced the stale blanket branching deferral with the current supported-continuation boundary |
| [Presentation](../specs/contracts/scenario-presentation.md) | Separated publication, delivery, model exposure, researcher lineage, and safe agent perspectives |
| [Round metrics](../specs/contracts/round-metrics.md) | Distinguished knowledge measurements from world-state metrics; required an explicit publication path for behavioral feedback |
| [Technical design](../specs/design/technical-design.md) | Added dated clarification of current versus proposed space features, recorded policy memory, and external tool/adapter boundaries |
| [Market design](../specs/design/market-spec.md) | Corrected interpretation of two-reader private channels, pack-generated signal noise, timing, optional space feeds, and monitor permissions |
| [Storage design](../specs/design/storage-design.md) | Separated durable bytes/access labels from simulated knowledge; specified lineage, delivery cutoff, and continuation requirements |
| [UI design](../specs/design/ui.md) | Added requirements for interpreting source/projection/delivery evidence without inferring knowledge from membership or filters |
| [Implementation plan](../specs/plans/implementation-plan.md) | Added space-aware gates to the older direct-delivery milestones and experiment configuration requirements |
| [Next steps](../specs/plans/next-steps-plan.md) | Mapped space requirements to live validation, treatment design, attribution, scaling, calibration, and continuation |
| [Roadmap](../specs/plans/roadmap.md) | Distinguished the initial factual-memory proposal from broader deferred belief/retrieval research and required space boundaries for tools and future packs |
| [Memory proposal](../specs/proposals/agent-memory.md) | Re-reviewed explicit topology, publication/read semantics, notebook validation, causality, and replay; no further change needed in this pass |

The seven original design/plan documents receive clearly dated addenda. Their
original bodies and immutable `docs/sources/` exports remain preserved. Addenda
clarify interpretation rather than retroactively changing historical validation.

## Sweep 1: knowledge and communication semantics

Reviewed source versus projection, static readers/writers, system publication,
route disclosure, top-level redaction, delayed receipt, duplicate paths, legacy
views, summaries, prompt selection, and observer authority. Checked against
`core/spaces.py`, `core/space_runtime.py`, `core/engine.py`, and the market's
`spaces.py`, `data.py`, and feed configuration. Fixed missing requirements and
the mismatch between the original two-reader private example and current schema.

## Sweep 2: persistence, interpretation, and capability claims

Reviewed researcher access versus simulated actor knowledge, external memory/tool
boundaries, metrics as feedback, recorded observations, replay, branch inheritance,
and proposed versus implemented features. Checked checkpoint reconstruction in
`services/checkpoints.py`, branch publication in `services/branching.py`, and the
existing private-space branch fixture in `tests/test_branching.py`. This was source
inspection, not a new execution of that fixture. Corrected the space spec's stale
branching claim while retaining the restriction on arbitrary topology changes.

## Validation boundary

Final checks passed: 376 local Markdown targets resolve; all thirteen specs appear
in this review; all seven original design/plan bodies and four immutable source
snapshots are preserved; fenced blocks are balanced; `git diff --check` passed.
Runtime suites were not run because this is a
documentation-only change. The acceptance cases added to specs are requirements
for relevant implementation work; their presence is not evidence that every case
already has automated coverage. Broad features such as dynamic membership,
generative transforms, notebook memory, and agent-facing retrieval remain deferred.
