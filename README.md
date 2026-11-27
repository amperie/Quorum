# Quorum

Quorum is a framework for reproducible experiments with interacting agents. It lets researchers define an environment, give agents different policies and information, introduce controlled interventions, and compare the resulting behavior.

The project combines a deterministic simulation engine, extensible scenario packs, experiment orchestration, and persistent run storage. It includes a synthetic stock market and experiments exploring how information and moderation affect agent decisions and market outcomes.

## Core capabilities

- **Agent simulation:** coordinate agents on a shared event timeline, with explicit action ordering, public and private observations, and configurable information delays.
- **Scripted and model-driven behavior:** use deterministic policies or model-backed agents, with call budgets and recorded requests, responses, and failures.
- **Controlled experiments:** run matched scenarios across seeds and intervention arms, compare outcomes, and retain failed or incomplete runs in reports.
- **Reproducibility and replay:** record committed transitions, configuration, model evidence, and implementation provenance. Replay compatible recordings without calling model providers again.
- **Results and analysis:** inspect events, state, metrics, artifacts, and paired summaries through application services and command-line tools. Scenario packs provide their own domain-specific outputs and reports.
- **Extensible scenarios:** add environments, policies, metrics, and reporting through scenario plugins without changing the core engine.

## Included scenarios

**Toy transfer** is a small example for learning the framework and checking agent interactions, message delivery, and replay.

**Synthetic stock market** models trading with finite cash and inventory, order matching, auctions, trading sessions, settlement, fees, corporate actions, and funded lending. Accounting checks track resources throughout each run.

**E1 information and intervention experiments** compare clean and rumor-campaign conditions with moderation controls. They support scripted and model-driven participants and report both individual-arm outcomes and paired differences.

## Run storage

Run execution and result services use a shared storage interface. The default backend stores records and artifacts on the local filesystem; an optional PostgreSQL/MinIO backend uses PostgreSQL as the system of record and MinIO for artifact bytes.

Both backends support recording, queries, replay inputs, portable export/import, and dependency-aware deletion. Storage classes own persistence and object cleanup, so callers do not need to know which backend is selected. Deployment settings live in YAML and storage credentials in `.env`. Database tooling tracks applied migrations and supports consolidating migration files while preserving their history.

## Typical workflow

Define a scenario in YAML, run a single simulation or a paired experiment, inspect its results, and replay the recorded execution to verify it. Use the CLI and application services locally, or select the database/object-storage backend for a shared deployment.

The engine, scenario packs, offline experiments, and both storage backends are implemented and tested. A graphical UI is designed but not implemented. Live-model acceptance and checkpoint-based execution resume remain outstanding; the market is a synthetic research environment rather than a calibrated trading venue.

## Documentation

- [Documentation index](docs/README.md)
- [Configuration and CLI](docs/config-reference.md)
- [Backend-based execution and storage setup](docs/storage-usage.md)
- [Creating a scenario pack](docs/creating-a-pack.md)
- [Market functionality](docs/market-agents.md) and [E1 experiments](docs/e1-implementation.md)
- [Storage design](docs/storage-design.md) and [database migrations](db/README.md)
- [UI design](docs/ui.md)
- [Test guide](docs/end-to-end-tests.md) and [engine/storage acceptance evidence](docs/engine-integration.md#final-acceptance)
