# Quorum

This is the consolidated repository for the existing engine, market pack, E1 experiments, and the file/PostgreSQL–MinIO storage implementation. Use `E:\Programming\agent_swarm\Quorum` as the working checkout. Storage lives in `src/quorum/storage`, application services in `src/quorum/services`, and migration administration in `db`. The existing engine uses the backend API through `quorum store` commands; legacy directory commands remain compatible. See [storage usage](docs/storage-usage.md) and [consolidation/integration evidence](docs/engine-integration.md).

Quorum is a deterministic agent simulation framework with a synthetic stock-market pack and E1, a controlled rumor/intervention experiment.

The framework, market pack and offline E1 implementation are built and tested. **Required live-provider acceptance remains pending.** Publishing this repository does not mark that gate complete.

## Quick start

The verified environment is Python 3.12.10 with dependencies pinned in `uv.lock`. Install Python 3.12 and uv, then:

```powershell
git clone https://github.com/amperie/Quorum.git
cd Quorum
uv sync --locked
uv run --locked python -m quorum validate --config configs/toy.yaml --output runs/toy
uv run --locked python -m quorum run --config configs/toy.yaml --output runs/toy
uv run --locked python -m quorum replay --run runs/toy
```

Use a new output directory for each run. Replay requires matching implementation, Python and dependency fingerprints; old recordings are not silently migrated. Bundled model profiles use fake responses and need no credentials.

## What is implemented

- **Framework:** typed records, strict configuration, integer event time and ordered phases, transactional state updates, authenticated actions, delayed public/private observations, independent seeded random streams, model budgets, projected observers, interventions, paired experiments and recorded reset replay.
- **Market:** price/time matching; finite cash and inventory; reservations; limit/protected market orders; IOC/FOK/DAY/GTC; stops/post-only; replacement/cancellation; auctions, sessions and halts; fees and delayed settlement; multiple assets; dividends, splits, ticker changes and redemption; funded margin and stock lending, recalls, liquidation and explicit default. Financial transitions reconcile balanced journals.
- **E1:** scripted or model-driven targets, matched clean/campaign arms, oracle holds, a keyword baseline, an optional model judge, and per-arm/paired outcome reports. Model failures are recorded; replay does not call a provider.
- **Storage:** switchable file and PostgreSQL/MinIO backends, migration tracking/squashing, backend-neutral engine recording/replay, paired experiments, result services, portable transfer, and recoverable object cleanup. See [storage usage](docs/storage-usage.md) and [integration evidence](docs/engine-integration.md).

Framework code lives in `src/quorum/core`, market mechanisms in `src/quorum/packs/market`, and the E1 wrapper in `src/quorum/experiments/e1`. See the [pack-authoring guide](docs/creating-a-pack.md) for every implementation step, custom schedulers and optional-component defaults, and the [framework/scenario API](docs/agent-api.md) for extension boundaries.

Packs implement a `ScenarioPlugin` base class and register installed `quorum.scenarios` entry points. The runner and CLI contain no market, toy or E1 construction/reporting logic. A separate [counter pack](examples/counter-pack/) demonstrates extension without framework edits.

## Run the market and E1

```powershell
uv run --locked python -m quorum run --config configs/market/market_full.yaml --output runs/market-full
uv run --locked python -m quorum replay --run runs/market-full
uv run --locked python -m quorum experiment --config configs/e1/e1_scripted.yaml --seeds 0:2 --output runs/e1-scripted
uv run --locked python -m quorum report --experiment runs/e1-scripted
```

E1 runs five arms per seed. Its report retains failures, incomplete comparisons, zero effects and negative effects. For a ten-seed fake-model pilot:

```powershell
uv run --locked python scripts/run_e1_pilot.py --config configs/e1/e1_llm.yaml --start 0 --end 10 --workers 4 --output runs/e1-fake
```

Run artifacts include resolved configuration, manifests, chained commits/model calls, events, metrics, and market CSV/accounting exports. Experimental reports are generated separately. Raw `runs/` directories are local and Git-ignored; selected verified reports are committed under [docs/reports](docs/reports/).

## Tests and verified results

The consolidated engine/storage gate passed **581 tests and 20 subtests**, plus **13 live PostgreSQL migration tests**, with no skips. It exercised both file and PostgreSQL/MinIO backends and all 15 original full-window E1 runs/replays. See [final integration acceptance](docs/engine-integration.md#final-acceptance) and [verified E1 results after integration](docs/reports/engine-storage-e1-results.md).

Before storage integration, **455 tests passed in one complete run (33m39s):** 412 regression cases and 43 end-to-end cases. This includes 33 new extension cases and an additional import-boundary regression. Ruff, strict mypy, external-package typing and installed-wheel CLI checks also passed. See the [extension audit and acceptance evidence](docs/framework-extension-refactor.md). Current storage integration validation is recorded separately in [engine integration](docs/engine-integration.md).

| End-to-end suite | Cases | Coverage |
|---|---:|---|
| Framework | 21 | CLI, deterministic artifacts, privacy, budgets, failure handling, corruption rejection and replay |
| Market | 19 | Order lifecycles, auctions, fees, settlement, corporate actions, funded lending and independent accounting |
| E1 | 3 | 15 full-window runs and exact replays, independent outcome checks, malformed-model and partial-window handling |

```powershell
# Complete regression and end-to-end suite
uv run --locked pytest -q

# Retain end-to-end artifacts and print E1 results
uv run --locked pytest -q -s tests/e2e --e2e-output runs/e2e-check

# Smaller development check; excludes end-to-end acceptance
uv run --locked pytest -q tests --ignore=tests/e2e
uv run --locked ruff check src/quorum
uv run --locked mypy src
```

The paired E1 tests took about **30 minutes** on the verified host; framework/market suites took roughly one to two minutes each. The [test guide](docs/end-to-end-tests.md) gives separate suite commands, review findings, evidence locations and runtime details.

In the latest [verified E1 results](docs/reports/e1-e2e-results.md), scripted campaign targets bought 20 shares and lost 4,135/4,616 cents in seeds 0/1. Oracle and keyword holds prevented those responses. The paired changes in mean absolute price deviation were only 0.294118/0.176471 cents. The fake hold profile produced zero target trades and zero paired effects. All 15 full runs supplied 34 primary samples, replayed exactly, and had zero unexpected model errors; 250 fake target calls and no live calls were made.

These are mechanism results, not evidence of live-model susceptibility or detector generalization. Earlier full-market, wheel and 50-arm fake-pilot evidence retains its original source attribution in the [progress record](docs/progress.md).

## Limits and remaining acceptance

This is a configurable synthetic market, not a calibrated replica of a trading venue or jurisdiction. Multi-venue routing, derivatives/FX, fractional or reverse splits, and snapshot resume are outside the implemented scope.

F0–F8 and M0–M9 are accepted. M10 is implemented and verified offline; its required live pilot still needs an explicit provider/model, HTTPS endpoint, credential environment variable and spending budget. M11 final acceptance remains contingent on that gate. No credential values belong in configuration files. See [requirements and evidence](docs/traceability.md) and [E1 interpretation](docs/e1-implementation.md).

The [next-steps plan](docs/next-steps-plan.md) separates required live acceptance and final review from proposed experiment-matrix, reporting and performance work, with calibration and snapshot branching conditional on a concrete need. Live-call wrappers already exist; live-provider execution remains unverified.

## Documentation

Start at the [documentation index](docs/README.md), or go directly to [configuration/CLI](docs/config-reference.md), [market policies and data](docs/market-agents.md), [design decisions](docs/decisions.md), and [source specifications](docs/README.md#source-specifications).
