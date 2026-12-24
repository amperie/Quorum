# Specification index

Specs are grouped by purpose. A document's location does not imply implementation
or acceptance; retain its dated status and consult code and linked validation.
For commands, usage guides, and reports, use the [documentation index](../README.md).

## Proposals

| Spec | Status and scope |
|---|---|
| [Agent memory](proposals/agent-memory.md) | Deferred proposal: factual information-space artifacts, private notebooks, bounded context, isolation, replay, and evaluation |
| [AI-first declarative UX and scenario-pack boundary refactor](proposals/ai-first-ux-refactor.md) | Deferred TODO: independent Quorum UI engine, semantic pack contracts, migration, AI authoring governance, automated UX review and phased acceptance gates |

## Implementation contracts

These describe implemented interfaces. Verify against current code when changing
them; historical design diagrams are not substitutes for these contracts.

| Contract | Scope |
|---|---|
| [Agent and scenario API](contracts/agent-api.md) | Policies, observations, actions, and extension boundaries |
| [Framework agent runtime](../agent-runtime.md) | Custom agents, generic loops, system prompts, typed tools, completion, and replay |
| [Advertised information spaces](../information-space-descriptions.md) | Authored descriptions, advertised claims, enforced permissions, and UI evidence |
| [Creating a scenario pack](contracts/creating-a-pack.md) | Pack implementation and validation requirements |
| [Information spaces](contracts/information-spaces.md) | Visibility, writes, routing, delivery, and replay |
| [Scenario presentation](contracts/scenario-presentation.md) | Pack-owned UI payloads and charts |
| [Round metrics](contracts/round-metrics.md) | Pack-owned measurements sampled by round |

## Design documents

These contain design intent and dated implementation notes. They may include
unimplemented proposals; consult the current contracts and usage guides.

| Design | Scope |
|---|---|
| [Framework technical design](design/technical-design.md) | Original architecture export and dated addenda |
| [Market scenario](design/market-spec.md) | Original market design and planning contract |
| [Storage](design/storage-design.md) | Storage architecture and implementation notes |
| [Explorer UI](design/ui.md) | UI target design, API proposals, and dated implementation notes |

## Plans

| Plan | Scope |
|---|---|
| [AI-first UX refactor phased execution](plans/ai-first-ux-implementation-plan.md) | Planned: dedicated branch, eight phases, two sweeps per phase, full end-to-end validation and additional final end-to-end bug sweep |
| [Implementation plan](plans/implementation-plan.md) | Original v0.2 milestones and dated acceptance/research addenda |
| [Next steps](plans/next-steps-plan.md) | Dated follow-on acceptance and research plan |
| [Roadmap](plans/roadmap.md) | Deferred capabilities and research directions |

## Filing and maintenance

Machine-readable configuration schemas remain in [docs/schemas](../schemas/).
Feature guides such as [Ray execution](../ray-execution.md),
[run branching](../run-branching.md), [market negotiation](../market-negotiation.md),
and [raw recording](../raw-recording.md) retain their usage and validation context
in `docs/`; they complement the specifications above.

- Put new unimplemented designs in `proposals/` with a date, status, scope,
  integration points, and acceptance criteria.
- Treat information spaces as a first-class design concern in specs involving
  agent knowledge, memory, communication, observations, or interventions. Specify
  space roles, readers/writers, publication, routes/transforms/delays, delivered
  views, and replay evidence. Explain when a dimension is unaffected; do not assume
  that mentioning a prompt or storage artifact defines information access.
- Maintain implemented interface requirements in `contracts/`; link their
  verification evidence rather than treating historical test counts as current.
- Keep operator guides and execution recipes in `docs/`, validation logs beside
  their existing evidence, and diagnostic reports in `docs/reports/`.
- Preserve immutable original exports in [sources](../sources/) and diagrams in
  [images](../images/). Update relative links when moving a spec.
- Mark superseded decisions explicitly and link their replacement. Do not silently
  rewrite historical acceptance claims or maintain competing current specs.

The 2026-11-30 reorganization moved twelve existing specifications into these
groups and added the memory proposal. Original source snapshots were retained.
The subsequent [information-space review](../reports/information-space-spec-review.md)
records coverage, corrections, and the distinction between current capabilities
and future acceptance requirements across all thirteen specifications.
The [code enforcement review](../reports/information-space-code-review.md) records
the subsequent fixes, two bug sweeps, validation results, and remaining boundaries.
