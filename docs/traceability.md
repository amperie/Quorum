# Implementation traceability

Implementation-plan v0.2 governs conflicts with the linked design/spec/roadmap. Exact source snapshots are in sources/. Evidence and both bug sweeps for every accepted milestone are in progress.md. F0-F8 and M0-M9 passed. M10 is implemented and tested offline; its full 50-arm fake development pilot passed and live-provider acceptance remains pending. M11 final completion is not claimed.

| Requirement | Implementation | Demonstrated evidence |
|---|---|---|
| 4 / 4A: generic ownership and framework-first build | core/contracts, registry, scheduler, engine; packs/toy_transfer | tests/core and tests/toy; framework-acceptance.md; F0-F8 precede market commits |
| F0: strict config, install and offline CLI | core/config.py, cli.py, pyproject.toml, uv.lock | invalid schemas/fields/types/paths; CLI installation/validate/run/replay |
| F1: immutable typed records/canonical hashes | core/contracts.py, codec.py, registry.py | round trips, mutation isolation, nonfinite rejection, schema/registration errors |
| F2: clock, phases, ordering, horizon | core/scheduler.py | permutation oracle, same-time ordering, past/phase rejection, event-budget failure |
| F3: transactional commit/rollback | core/engine.py, recording.py | candidate failure/I/O failure cannot publish state; exactly-once client IDs |
| F4: frozen views/authenticated actions/delivery | core/agents.py, delivery.py | frozen simultaneous views, forged identity rejection, delayed/private routing, late stream ordering |
| Design section 6: minimal opt-in information spaces | core/spaces.py, space_config.py, space_runtime.py; engine/delivery integration | [Scope and phase evidence](information-spaces-progress.md): static access, versioned identity/delay/redaction, provenance, holds, rollback and exact replay; broader target features remain deferred |
| F5: scoped randomness and model gateway | core/randomness.py, models.py | independent streams; timeout/provider/schema/budget fallbacks; no provider during replay |
| F6: durable journal and reset replay | core/recording.py, replay.py | chained commit/model records, corruption/truncation detection, code/runtime/config fingerprints |
| F7: projected observation/holds/paired reset | core/observers.py, experiments.py | no private observer access; hold-before-delivery; fresh state per arm; explicit failures |
| F8: non-market acceptance | packs/toy_transfer | balances 3/2, rejection, held-message paired report and exact replay |
| 5: integer accounts/reservations/obligations | market/types.py, accounting.py, broker.py | balanced cash/security/issuance journals; reservation and economic/settled reconciliation |
| 6: market timing and information arrival | core scheduler; market/data.py, scenario.py | receipt/feed phase boundaries; pending data excluded; cancel acknowledgment precedes re-entry |
| 7: continuous matching and lifecycle | market/book.py, broker.py, advanced.py | price/time, multilevel fills, IOC/FOK/market protection, atomic replace, cancel races/self-trade, stops/post-only |
| 8: auctions/sessions/controls | market/auction.py, sessions.py, controls.py | golden uncross, tie rules vs tick-grid oracle, self-cross removal, DAY expiry, halt/reopen |
| 9: fees/clearing/settlement | market/clearing.py | exact fee fixture, lag 0/1 with trading-date gaps, conservative reuse, explicit settlement failure |
| 9: margin/lending/default | market/margin.py, risk.py | finite funded credit/locates, collateral, daily fees, recalls, protected unfilled liquidation, default and replay |
| 10: multi-asset/corporate actions | market/corporate.py, shared account reservations | cross-asset cash contention, funded dividends, split loans/obligations, rename/halt/delist, idempotency |
| 10: public/private data and announcements | market/data.py; E1 forum wrapper | typed anonymous exchange fields, own-only account/loan data, private noisy signals, delayed delivery, separate forum holds |
| 11: participant families/model action API | market/agents.py | finite maker, noise, value, momentum, parent cap, scripted/recall, semantic/action/broker checks |
| 11: realism diagnostics/sensitivity | market/diagnostics.py; runner sensitivity | reports/m7-*; spread/depth/turnover/returns/clustering/imbalance/cancels/inventory/impact/recovery/no-trade/default |
| 12: strict profiles and resolved config | core/config.py; market/config.py; e1/config.py; runner.resolve_config | mandatory market/E1 profiles; expanded scenario/policy defaults; actual output path/effective latency; invalid configs fail before artifacts |
| 13: campaign/oracle/detector contracts | experiments/e1/{scenario,agents,factory}.py | golden two-level response versus no held-target order; matched controls; opaque identities; observer allowlists |
| 14: primary outcome/P&L/paired comparisons | experiments/e1/{metrics,report}.py | exact 34-sample window, partial-window nulls, endowment-adjusted mark, raw negative differences, failed/missing pairs |
| 15: complete operational artifacts | market/artifacts.py; runner; core recorder/replay | CSV/journal/metrics/summary projections verified during replay; artifact write failure cannot finalize success |
| M10: model target/optional judge | experiments/e1/models.py; e1_llm.yaml | fake target/judge causality/privacy/failure/replay tests; 50 complete fake arms with no model errors, current full campaign replay; live provider gate pending |
| M11: final handoff | this table, API/config docs, root README | offline handoff documented and repository publication explicitly requested; 421 cases across documented commands and lint/types passed; earlier revisions passed installed-wheel run/replay/tamper rejection and full-market run/replay; live-provider gate and final milestone acceptance remain pending |

## Representation choices

- A partially filled resting order has status=open and filled_quantity>0, with remaining/original/authorized quantities recorded. This avoids a second mutable partial-fill status.
- Accounts aggregate pending amounts; dated clearing obligations retain the authoritative per-trade settlement dates. Economic and settled holdings are exposed separately.
- Exchange public snapshots contain separately typed depth, anonymous trades, sampled prices and official announcements. They share one exchange-feed latency. Account/receipt streams and forum delivery are separate; independent per-topic exchange latencies are not advertised.
- Margin marks, 50%/30% equity thresholds, 100% marked short collateral, 252-session annualization, fixed grace periods and no assumed default recovery are documented synthetic policies.
- The latest delivered snapshot is shown to policies, while full publications and commits remain recorded. Exact replay requires the matching source fingerprint and runtime; old recordings are not silently migrated after source changes.

## Scope and validation limits

Implemented mechanisms are not empirically calibrated. Multi-venue routing, derivatives, FX, reverse/fractional splits, iceberg/pegged orders, jurisdiction-specific compliance and snapshot resume are outside this plan's implemented scope. Live model behavior is not inferred from scripted or fake results. No required live gate is being silently deferred or claimed complete.

Three requested codebase-wide bug sweeps, ten resolved findings and eleven added regression cases are documented in [three-bug-sweeps.md](three-bug-sweeps.md). Final full-market run/replay and isolated-wheel verification passed after the fixes.

Two additional passes resolved delayed-settlement recall sizing and replay status integrity defects; nine new cases and final verification are documented in [two-more-bug-sweeps.md](two-more-bug-sweeps.md).

Separate [end-to-end suites](end-to-end-tests.md) verify the framework (21 cases), market (19), and E1 (3), including 15 full paired runs and 15 exact replays. [E1 results and provenance](reports/e1-e2e-results.md) retain zero/small effects and distinguish scripted/fake behavior from live-provider acceptance.


## Planned next work (not implemented by the planning addendum)

[Next-steps plan](specs/plans/next-steps-plan.md), mirrored in implementation-plan section 19, records:

| Item | Classification | Dependency / acceptance boundary |
|---|---|---|
| N0: live E1 pilot | Required validation/configuration; wrappers exist | Explicit provider/model/endpoint/credential environment and budget; target/oracle before detector arms; full evidence and provider-free replay |
| N1: M10/M11 closure | Required acceptance review | N0 plus requirement coverage, required checks and documented bug sweeps |
| N2: versioned experiment matrix | Recommended new implementation | Preserve baseline E1; freeze family/seed splits and retain every outcome; live expansion follows N0 and budget authorization |
| N3: attribution and uncertainty | Recommended new implementation | N2 identities for grouped studies; paired attacker benefit/target harm, costs, independent-unit uncertainty and missingness |
| N4: profiling and performance | Recommended before larger sweeps | Measured baselines and a concrete target; preserve invariants, visibility, durability, canonical behavior and replay |
| N5: empirical calibration | Conditional extension | Specific research claim and suitable reference data; separate calibration/held-out evidence before realism claims |
| N6: snapshot resume/branching | Deferred conditional extension | Concrete recovery/continuation use case; complete state, exact restore, lineage and sibling isolation |

These entries do not expand the original acceptance gate retroactively, claim implementations that do not exist, or initiate live spending. Additional venues, complex orders, derivatives, scenario packs and advanced monitors remain need-driven roadmap work.


## Current extension and UI additions - 2026-11-28

| Capability | Implementation | Verification/reference |
|---|---|---|
| Versioned pack-owned interpretation | core/presentation.py; plugin hooks; services/story.py; pack presentation modules | tests/test_presentation.py, tests/test_story_api.py; scenario-presentation.md |
| Pack-owned snapshot series | services/inspection.py delegates to plugin decoders | tests/test_inspection.py; market and E1 nested-state coverage |
| Interpretable default views and bounded interactions | run-detail.js, story.js, inspection.js | 28 clean browser cases on file and PostgreSQL/MinIO; ui-design-review.md |
| SQL evidence paging and scalar boundary checks | storage/postgres_explorer.py, postgres_minio.py | tests/test_explorer_storage.py; returned row bounds and pinned cutoffs |
| AI pack-authoring handoff | creating-a-pack.md, scenario-presentation.md | documentation-review.md; required/optional contract and recording matrix |

These additions do not close M10/M11's full live-provider gate or implement
checkpoint execution resume, arbitrary dashboard renderers or saved statistics.
