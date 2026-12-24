# Quorum documentation

Start with the [specification index](specs/README.md) for implementation contracts,
design documents, plans, and proposals. The [agent-memory proposal](specs/proposals/agent-memory.md)
records the deferred design for information-space artifacts and private notebooks.
Usage guides and validation evidence remain in this documentation directory.

Cooperative agents: [deterministic scheduling pack](cooperative.md) and
[staged implementation evidence](cooperative-progress.md).

Storage: [design](specs/design/storage-design.md), [raw recording and deferred ingestion](raw-recording.md), [usage](storage-usage.md), [implementation evidence](storage-implementation.md), and [database migrations](../db/README.md).

The [critical analysis and archive guide](critical-analysis.md) covers publication
policies, database-backed charts, lazy content, materialization, legacy backfills,
and the framework/pack API. See its [validation ledger](analysis-publication-progress.md)
for the current implementation checks and remaining work.

UI: [current usage](ui-usage.md), [run branching](run-branching.md), [pack presentation contract](specs/contracts/scenario-presentation.md), [design iterations and latest validation](ui-design-review.md), and [target design specification](specs/design/ui.md). Outcome cards and summaries are pack-owned; inspection and comparisons read recorded evidence, while explicit branch launches create independent continuations. The design API catalog includes proposals, not only implemented routes.

Deferred work: [AI-first declarative UX and scenario-pack boundary refactor](specs/proposals/ai-first-ux-refactor.md) is the self-contained Quorum to-do for the future refactor. The existing pack and presentation contracts remain in force until that work is commissioned and verified.

Current performance work and measured limits: [run workflow implementation](performance-implementation.md).

## Agent runtime and information spaces

The framework provides custom-agent interfaces, generic single-call and looping
agents, provider profiles, system prompts, actor-scoped tools, explicit completion,
and recorded tool replay. The market pack is migrated; cooperative deterministic
policies and legacy synchronous policies remain supported.

- [Runtime API and pack authoring](agent-runtime.md)
- [Space descriptions, advertised claims, and transformations](information-space-descriptions.md)
- [Four phases, bug sweeps, replay and UI evidence](agent-runtime-progress.md)

The December 8 follow-up resolved the task-panel typing error: mypy passed all
188 source files. Additional sweeps passed 91 runtime/service and 14 UI/presentation
tests; 33 frontend tests and the production build passed. These were local/offline
checks, not live-provider or remote-storage acceptance.

## Other implementation and acceptance status

The engine, market pack, offline E1, information spaces, both storage backends,
raw recording/deferred ingestion, Linux lifecycle tools and pack-driven explorer
are implemented. The November UI gate passed 28 browser cases on both backends plus
13 migration checks; the broad gate passed 149 cases, with two outdated browser
selectors corrected and covered by that clean rerun. See [UI validation](ui-design-review.md).
Earlier [combined recording acceptance](raw-recording.md) includes 15 full E1
scripted/fake runs and exact replays. Test counts are scoped to their dated gates,
not a claim that every latest feature was tested in one run.

Live-provider acceptance remains open. Nova Micro/GPT-OSS access probes succeeded;
a Nova study completed one arm before source edits invalidated its stable-checkout
window. Consult [live timing](e1-live-performance.md), provider recipes and
[traceability](traceability.md), not old blocker paragraphs in historical logs.
The [root README](../README.md) is the maintained overview.

Latest [E1 results after integration](reports/engine-storage-e1-results.md) and [machine-readable metrics/provenance](reports/engine-storage-e1-results.json) are committed. Large raw run directories remain local and Git-ignored. Historical reports retain their recorded source-revision attribution.

## Implementation and operation

- [Fresh review follow-up: fixes, compatibility and validation](fresh-review-followup.md)

- [Next implementation and research steps](specs/plans/next-steps-plan.md)
- [Configuration and CLI](config-reference.md) and [generated schemas](schemas/README.md)
- [Information-space descriptions, advertised claims, and model access](information-space-descriptions.md)
- [Experiment, arm, and run navigation: metadata and validation](ui-navigation.md)
- [Linux server setup, upgrades and component lifecycle](linux-setup.md)
- [Model errors, diagnostics and retries](model-errors.md)
- [Experiment-owned storage, artifact backfill and deletion](experiment-owned-storage.md)
- [End-to-end suites and result artifacts](end-to-end-tests.md)
- [Run workflow performance: two sweeps and measured results](run-workflow-performance.md)
- [AI scenario-pack implementation specification: all interfaces, recording and UI](specs/contracts/creating-a-pack.md)
- [Complete presentation payload and chart contract](specs/contracts/scenario-presentation.md)
- [Documentation audit and review evidence](documentation-review.md)
- [Information spaces: configuration, access, routing and replay](specs/contracts/information-spaces.md)
- [Information-space phase gates and verification](information-spaces-progress.md)
- [Two additional information-space bug sweeps and end-to-end results](information-spaces-review.md)
- [Project-wide pre-publication bug sweeps](project-bug-sweeps.md)
- [Generic extension refactor and verification](framework-extension-refactor.md)
- [Framework, scenario and agent API](specs/contracts/agent-api.md)
- [Market policies, data and limits](market-agents.md)
- [Two-sided stock markets: configurable information events and allocative efficiency](portfolio-market.md)
- [Efficiency diagnostics: accounting, evidence, performance and backfill](efficiency-diagnostics.md)
- [Continuous customer demand, two-sided trading and private information spaces](continuous-market.md)
- [Randomized quotes, private-value efficiency and market information spaces](market-allocative-efficiency.md)
- [E1 contract and interpretation](e1-implementation.md)
- [Current E1 integration: OpenRouter validation](e1-openrouter-validation.md)
- [Bedrock validation and comparison recipes](e1-bedrock-validation.md)
- [Requirement traceability](traceability.md)
- [Milestone gates, bug sweeps and evidence](progress.md)
- [November 29 market and UI acceptance](today-acceptance.md)
- [Three codebase bug sweeps](three-bug-sweeps.md)
- [Two additional bug sweeps](two-more-bug-sweeps.md)
- [Design decisions](decisions.md)
- [Diagnostic and paired reports](reports/)

## Source specifications

Original Markdown exports of all four Google Docs in the Agent Swarm Framework Drive folder were captured November 25, 2026 (America/Los_Angeles). The implementation plan, technical design and roadmap also include synchronized, dated November 26 next-step addenda; immutable original text snapshots remain in `sources/`.

- [Quorum: Agent Swarm Framework Technical Design](specs/design/technical-design.md)
- [Quorum: Market Scenario Pack Spec](specs/design/market-spec.md)
- [Stock Market Pack and E1 — AI Implementation Plan v0.2](specs/plans/implementation-plan.md)
- [Quorum: Roadmap (Deferred Work)](specs/plans/roadmap.md)

Original headings, tables, code examples and embedded diagrams are preserved; diagrams are in `images/`. Each document links to its Google Docs source. Original wording and specification differences are retained, with the dated addenda explicitly distinguishing current implementation status, required acceptance and proposed extensions. Implementation-plan v0.2 and its dated section 19 govern the next-step ordering.

Canonical checkout and main-only workflow: [repository location](repository-location.md). Original [UI mockups](mockups/README.md) are retained alongside the implementation.


## Updated live market experiments

Both the [five-model negotiation](market-negotiation.md) and
[stronger paced Bedrock study](portfolio-stronger-study.md) now configure framework
loops and two private pair rooms, with descriptions and advertised claims.
Their guides include offline preflight, recorded live smoke and full-study commands.
New runs are required. Readiness validation passed 77 regression tests and four
browser checks; no live-provider acceptance is claimed.
