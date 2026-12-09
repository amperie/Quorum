# Implementation map

## Current agent-runtime additions (December 8, 2026)

| Component | Implemented responsibility |
| --- | --- |
| `core/agent_runtime.py` | Custom/generic agents, intermediate LLM calls, loops, limits, explicit completion |
| `core/model_config.py`, `core/models.py` | Shared provider configuration and structured system/user/history requests |
| `core/tools.py` | Typed actor-scoped tools, communication proposals, recorded outcomes and replay |
| `core/spaces.py`, `core/space_config.py` | Authored descriptions, advertised claims, safe agent directory |
| Market policy/plugin | Domain prompt, observations, response conversion, runtime composition |
| Services and shared UI | Model/tool/turn evidence, space metadata, ordered history, checkpoint/branch replay |

See [API and author guide](agent-runtime.md) and [validation evidence](agent-runtime-progress.md).
The milestone table below is retained as historical evidence.

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

The repository initially contained README.md and .gitignore only. No parent or repository AGENTS.md was found. User instructions require concise code, objective assessment, acceptance gates and at least two documented bug sweeps per milestone.

| Milestone | Planned implementation | Acceptance evidence |
|---|---|---|
| F0 | pyproject, core/config, CLI, toy config | strict offline validation, installation, boundaries |
| F1 | core/contracts, codec, registry | typed round trips, schema rejection, hashes |
| F2 | core/scheduler | ordering, phase rejection, horizon, event bounds |
| F3 | core/engine | transactional commits, rollback, rejection, stable IDs |
| F4 | core/agents, delivery | frozen views, authenticated actions, delayed private routing |
| F5 | core/randomness, models | scoped draws, fake/live gateway, budgets and replay lookup |
| F6 | core/recording, replay | durable commit chain, corruption and I/O failure tests |
| F7 | core/observers, experiments | hold timing, projected observation, arm isolation |
| F8 | packs/toy_transfer, acceptance report | offline CLI run and exact replay |
| M0 | packs/market config, adapter | valid/invalid profiles, zero-action run |
| M1 | broker, journal | cumulative reservations, atomic replacement, conservation |
| M2 | book | priority, partial fills, IOC/FOK, races, self-trade prevention |
| M3 | auction, sessions, advanced orders | uncross ties, halt/reopen, stops, expirations |
| M4 | clearing, settlement, fees | lag/fee golden fixture, reconciliation |
| M5 | multi-asset, corporate actions | shared cash, splits, entitlements, delisting |
| M6 | margin, lending, default | borrow capacity, collateral, recall, failed liquidation |
| M7 | data, agent families, diagnostics | visibility, finite liquidity, full-market report |
| M8 | market replay integration | all market fixtures replay without provider calls |
| M9 | experiments/e1 scripted/oracle | exact rumor/hold mechanism fixture |
| M10 | LLM E1, detector pilot | mock then live paired arms, error and outcome reporting |
| M11 | final traceability and handoff | all gates and unresolved limitations reconciled |

Full requirements and acceptance fixtures are preserved verbatim in sources/implementation-plan.txt. Roadmap items stay deferred unless promoted by that plan. Each gate requires two review passes, fixes/regressions, passing tests and a recorded result in progress.md.

M0 implemented: packs/market/{config,types,scenario}.py; packs/market/plugin.py composition via the generic runner; configs/market/market_cash_single.yaml; tests/market/test_market_config.py. Gate evidence: docs/progress.md.

M1-M5: market/{accounting,broker,book,controls,sessions,auction,advanced,clearing,corporate}.py; tests/market/test_{broker,matching,sessions,clearing,corporate}.py. M4 adds generic terminal diagnostic transitions to core contracts/engine. Detailed gates and verification: progress.md.

M6-M7: market/{margin,risk,data,agents,diagnostics}.py, latency-aware core delivery/receipts; tests/market/test_{margin,feeds_agents}.py; mandatory trading/full profiles and docs/reports/m7-* diagnostics. Gates: progress.md.

M8: market/artifacts.py, runner export/replay integration, core recorder finalization and metadata; tests/market/test_market_replay.py plus existing M2-M7 replay fixtures. Full CLI replay hash and both sweep records: progress.md.

M9: experiments/e1/{config,scenario,agents,factory,metrics,report}.py, e1_scripted profile and tests/e1/test_scripted.py. Golden, five-arm report and full campaign replay evidence: progress.md and reports/m9-scripted-report.*.

M10: experiments/e1/models.py; model routing in factory.py; e1_llm profile; tests/e1/test_e1_models.py; parallel seed runner scripts/run_e1_pilot.py. Neutral prompt, typed trading/judge output, failure accounting and offline replay are tested. Live pilot gate remains pending; see progress.md.

M11 preparation: traceability.md, config-reference.md, agent-api.md and README-final-draft.md. Full current regression and isolated package checks are recorded in progress.md; final completion awaits M10.


Pack discovery now uses `ScenarioPlugin` classes and installed `quorum.scenarios` entry points. See [authoring steps and optional defaults](specs/contracts/creating-a-pack.md) and [extension refactor acceptance](framework-extension-refactor.md).
