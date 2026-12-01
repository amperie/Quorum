# Implementation decisions

Sources: implementation plan v0.2; technical design v0.7.2; market spec v0.1; roadmap v0.1, retrieved 2026-11-25. Complete text snapshots are in sources/. The current plan overrides conflicting source examples, as its section 2 explicitly states.

- D001: package and CLI are quorum (distribution quorum-sim), replacing the explicitly provisional swarmlab name. All plan commands map to python -m quorum.
- D002: use Python 3.12 for the locked development environment; package supports Python >=3.11. Strict Pydantic config, typed frozen domain dataclasses, PyYAML SafeLoader with duplicate-key rejection; no Hydra needed.
- D003: plan F2/section 6 require integer-microsecond event scheduling now, overriding main-spec synchronous ticks/deferred roadmap R9. Modeled arrival time never depends on wall-clock provider latency.
- D004: plan F1 narrow protocols supersede the main-spec full ABC hierarchy. No existing base classes exist to preserve. Domain handlers cannot access engine internals.
- D005: replay from reset is required; snapshot resume and arbitrary branch trees are deferred by plan F6, overriding main-spec branching scope. Never claim unsupported adapter capabilities.
- D006: plan sections 12–14 define the small E1 profile (one asset, scripted attacker, fixed rumor, hold, paired reset arms). Full-spec templates, NeuralSignal/quorum comparison, checkpoint Monte Carlo and statistical G1–G3 claims are not this deliverable.
- D007: plan broad market requirements override market-spec exclusions for margin, shorting, sessions and corporate actions. These remain required M milestones, disabled in the E1 profile.
- D008: plan E1 metric is last-trade absolute deviation in cents, not the main-spec midpoint basis-point D. Report units and metric version explicitly; never silently equate them.
- D009: run paths resolve relative to invocation directory. Validate is read-only; run creates output exclusively. Existing paths must not be overwritten.
- D010: F0 explicit unsupported-stage execution errors are allowed by the plan until F3–F8; this does not satisfy engine acceptance and must be removed before F8.

M1: Cancel/replace quantity is the desired remaining quantity. Resource reservations are balanced movements between available/reserved buckets; settled balances include reserves. Matching begins only at M2.

M3: hard collars use the configured reference, reset on a successful auction; market protection uses latest trade/reference. Stops reserve resources while dormant; activation recomputes market protection and expires on risk failure or non-continuous status. Cancel remains permitted while pending. A halted instrument needs explicit reopen; calendar boundaries cannot clear the halt. Arrival priority is (arrival time, engine sequence), not enqueue sequence alone.

M4: cash-mode fees are 0..10,000 bps; fee reservation uses per-share rounding at the maximum configured rate to cover fragmented executions. Larger fees fail validation until separate seller funding is specified. Nontrading day indices are relative to the simulation start. Terminal domain failures commit diagnostics atomically with failure_reason before the generic engine stops.

M5: instrument.symbol is the stable asset ID; ticker is the current order-routing/display symbol. Journal issuance equity balances supply changes. Split obligations retain original notional and execution history, with a separate cumulative quantity factor. Delisting retires pending shares while preserving trade cash due dates; redemption follows economic ownership. Corporate action IDs are idempotent only for identical payloads.

M6: margin uses a named finite cash lender and opt-in stock lenders. Owned shares fill before located shares; unused confirmed borrow returns on cancellation. Net economic holdings include lent claims and subtract borrowed liabilities once. Projected initial risk uses the worst one-sided outstanding-order exposure per asset (50% equity); maintenance is 30% of actual gross marked exposure. Own quotes do not determine that account's conservative mark. Short proceeds back 100% marked collateral; pending proceeds and reserved cover payments remain encumbered. Capitalized unpaid interest/fees/distributions are explicit loan claims, with repayment only from actual unreserved cash. No-liquidity liquidation leaves positions and debt intact and marks the account restricted/default; recovery is never assumed. Annual charges use 252 trading dates and integer ceiling. Margin remains opt-in, not an E1 default.


## Generic pack extension contract — 2026-11-26

The new construction boundary uses the `ScenarioPlugin` abstract base class. Existing narrow runtime contracts remain interfaces (`ScenarioProtocol`, `AgentPolicy`, `ObserverPolicy`, `ModelAdapter`, `CommitSink`); scheduler substitution adds `SchedulerProtocol`. This extends D004 without introducing domain-specific inheritance into the engine.

Installed `quorum.scenarios` entry points replace runner dispatch. Domain validation/defaults, policies, artifacts, experiment arms/reports and analyses belong to providers. There are no implicit toy policies or fallback toy reports. The market, toy and E1 providers use the same discovery path as the separate counter example. See [pack authoring](specs/contracts/creating-a-pack.md) and [audit evidence](framework-extension-refactor.md).

## Minimal information spaces — 2026-11-27

User requested phased implementation of named information spaces on existing
abstractions, with two bug sweeps and tests at each gate. The optional
`engine.information_spaces` topology uses static explicit reader/writer lists,
system publication permissions, source/projection records, and versioned
identity/delay/top-level-redaction routes. Queued delivery triggers downstream
routing, so a held intermediate item cannot propagate. The existing transaction,
observer, scheduler and replay contracts remain in use; no inheritance rewrite.

Reader-visible `SpaceItem` omits audit lineage and original data. Redaction returns
an immutable field projection rather than constructing an invalid original record.
Ordinary observer membership grants delivered content, not intervention authority.
Raw space events require privileged observer access. Existing scenario views and
direct messages remain explicit parallel paths; packs must deliberately migrate
them. Historical recordings retain strict source-fingerprint checks.

This is a subset of design section 6, not a claim that all communication now flows
through spaces. Dynamic membership, hierarchy, retention, runtime edits,
generative transforms and branching are deferred. See [the implementation
guide](specs/contracts/information-spaces.md) and [phase acceptance](information-spaces-progress.md).


## Pack-owned presentation and deferred evidence reads - 2026-11-28

Optional `ScenarioPlugin.presentation/explain/series/series_points` own scientific
meaning and recorded-state decoding. Generic UI owns navigation, pinned evidence,
rendering and access; do not add scenario-name dispatch to it. Standard scalar
projection, richer summary artifacts and explicit series binding are distinct
recording paths. See [authoring specification](specs/contracts/creating-a-pack.md) and
[complete UI payload contract](specs/contracts/scenario-presentation.md).

Default views show interpreted outcomes; raw metrics, files and configuration are
technical disclosures. State/chart/prompt reads are explicit and paged rendering
is bounded. PostgreSQL evidence reads filter and page in SQL. Work-volume tests
do not establish remote production latency; exact replay still requires the
recorded source/runtime environment. Validation: [UI review](ui-design-review.md).
