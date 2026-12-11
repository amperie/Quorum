# Outcome and communication presentation API

The framework renders data-only reports; scenario packs define their economic or task meaning. Both full-history and indexed runs use the same Outcomes view. It covers the whole recorded run and is independent of timeline filters. Final state details are a separate, collapsed, paginated section.

Implement these optional `ScenarioPlugin` methods:

- `outcome_artifacts(config) -> tuple[str, ...]`: small JSON artifact logical names required by the report. The framework retains these in future critical publications. Each artifact read has a 2 MiB budget and uses the selected run's pinned read view.
- `outcomes(config, artifacts) -> OutcomeReport | None`: pure projection with no storage access, execution, or LLM calls. `artifacts` contains only reports actually present. Use explicit unavailable values for missing evidence; never substitute zero.
- `communication_summary(content, config) -> EventSummary | None`: pure readable projection of an encoded message. Return important fields and short sections. The framework independently labels publication, routing, and delivery; a content summary must not imply receipt.

`OutcomeReport` contains a title, description, `EventSection` sections and `OutcomeTable` tables. A table declares its title, description, column labels and plain-text rows. Use descriptive units, explain benchmark assumptions, distinguish cash flows from profit, and keep row widths consistent with columns. The renderer escapes text and makes raw reports available only on expansion.

The market pack supplies efficiency, realized and available gains, per-asset trading activity, per-agent cash and behavior, and starting/final allocations. Cash change is not profit. Final holdings are economic holdings, including unsettled transfers. Portfolio efficiency aggregates gains and opportunities across valuation periods, excluding revaluation. Undefined or missing efficiency is unavailable, not zero.

Communications includes system observations as well as agent conversations. Agent-authored publications are shown first, with separate system-update, recipient-delivery and routing views. When no agent publications are recorded, the UI says so and shows system updates. Author filtering occurs before pagination and reads metadata without decoding every message. System feeds scoped to an agent or space include configured upstream source spaces; this does not establish receipt.

The access graph stays visible and selecting a space still shows its description, claims, permissions and routes. The repeated directory of every space beneath the graph is removed. Activity cards show pack-owned content summaries immediately, with space descriptions, advertised claims and raw data expandable. Raw message content loads only when expanded. Readable summaries are projected for at most 25 records per page, including older indexed runs. Shared content packs are reused within each page read.

Older imported runs can show the redesign immediately, but a report absent from their retained critical artifacts remains unavailable. Materializing existing archived evidence may restore those artifacts; no new simulation is required to reinterpret evidence already recorded. Packs without outcome hooks show an explicit unavailable report and retain access to final state details.
