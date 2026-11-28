# Quorum documentation

Storage: [design](storage-design.md), [raw recording and deferred ingestion](raw-recording.md), [usage](storage-usage.md), [implementation evidence](storage-implementation.md), and [database migrations](../db/README.md).

UI: [canonical design specification](ui.md), including screens, analysis workflows, web-server APIs, application-service interfaces, storage API extensions, delivery phases, and acceptance criteria. The read-only explorer includes phase 4 synchronized inspection/comparison and CLI lifecycle commands; see [startup and usage](ui-usage.md) and [implementation progress](ui-implementation.md). Saved analyses and executable forks remain deferred; remaining API catalog entries are proposals.

## Current status

The framework, market pack, offline E1, storage backends, and engine/storage integration are implemented. The [complete integration gate](engine-integration.md#final-acceptance) passed 581 tests and 20 subtests, plus 13 live PostgreSQL migration tests, including both backends and 15 full E1 runs with exact replay. OpenRouter live smoke checks pass; the latest seed-0 pilot failed on a provider error. Sanitized diagnostics and explicit retries are now implemented. Required full live-provider acceptance remains pending. The [root README](../README.md) is the maintained project entry point; [traceability](traceability.md) distinguishes implementation, verification and outstanding gates.

Latest [E1 results after integration](reports/engine-storage-e1-results.md) and [machine-readable metrics/provenance](reports/engine-storage-e1-results.json) are committed. Large raw run directories remain local and Git-ignored. Historical reports retain their recorded source-revision attribution.

## Implementation and operation

- [Next implementation and research steps](next-steps-plan.md)
- [Configuration and CLI](config-reference.md)
- [Linux server setup, upgrades and component lifecycle](linux-setup.md)
- [Model errors, diagnostics and retries](model-errors.md)
- [End-to-end suites and result artifacts](end-to-end-tests.md)
- [Create a pack: interfaces, custom schedulers and optional defaults](creating-a-pack.md)
- [Information spaces: configuration, access, routing and replay](information-spaces.md)
- [Information-space phase gates and verification](information-spaces-progress.md)
- [Two additional information-space bug sweeps and end-to-end results](information-spaces-review.md)
- [Project-wide pre-publication bug sweeps](project-bug-sweeps.md)
- [Generic extension refactor and verification](framework-extension-refactor.md)
- [Framework, scenario and agent API](agent-api.md)
- [Market policies, data and limits](market-agents.md)
- [E1 contract and interpretation](e1-implementation.md)
- [Current E1 integration: OpenRouter validation](e1-openrouter-validation.md)
- [Bedrock validation and comparison recipes](e1-bedrock-validation.md)
- [Requirement traceability](traceability.md)
- [Milestone gates, bug sweeps and evidence](progress.md)
- [Three codebase bug sweeps](three-bug-sweeps.md)
- [Two additional bug sweeps](two-more-bug-sweeps.md)
- [Design decisions](decisions.md)
- [Diagnostic and paired reports](reports/)

## Source specifications

Original Markdown exports of all four Google Docs in the Agent Swarm Framework Drive folder were captured November 25, 2026 (America/Los_Angeles). The implementation plan, technical design and roadmap also include synchronized, dated November 26 next-step addenda; immutable original text snapshots remain in `sources/`.

- [Quorum: Agent Swarm Framework Technical Design](technical-design.md)
- [Quorum: Market Scenario Pack Spec](market-spec.md)
- [Stock Market Pack and E1 — AI Implementation Plan v0.2](implementation-plan.md)
- [Quorum: Roadmap (Deferred Work)](roadmap.md)

Original headings, tables, code examples and embedded diagrams are preserved; diagrams are in `images/`. Each document links to its Google Docs source. Original wording and specification differences are retained, with the dated addenda explicitly distinguishing current implementation status, required acceptance and proposed extensions. Implementation-plan v0.2 and its dated section 19 govern the next-step ordering.

Canonical checkout and main-only workflow: [repository location](repository-location.md). Original [UI mockups](mockups/README.md) are retained alongside the implementation.
