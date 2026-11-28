# Quorum

Quorum is a framework for reproducible experiments with interacting agents. It lets researchers define an environment, give agents different policies and information, introduce controlled interventions, and compare the resulting behavior.

The project combines a deterministic simulation engine, extensible scenario packs, experiment orchestration, and persistent run storage. It includes a synthetic stock market and experiments exploring how information and moderation affect agent decisions and market outcomes.

## Working repository

Use **`E:\Programming\agent_swarm\Quorum`**, on **`main`**, for all project work. Do not create another checkout or worktree. See [repository instructions](AGENTS.md) and [consolidation record](docs/repository-location.md).

## Core capabilities

- **Agent simulation:** coordinate agents on a shared event timeline, with explicit action ordering, public and private observations, and configurable information delays.
- **Information spaces:** opt-in named spaces with static membership, versioned identity/delay/redaction routes, and recorded source-to-projection provenance. See the [guide and runnable example](docs/information-spaces.md).
- **Scripted and model-driven behavior:** use deterministic policies or model-backed agents, with call budgets and recorded requests, responses, and failures.
- **Controlled experiments:** run matched scenarios across seeds and intervention arms, compare outcomes, and retain failed or incomplete runs in reports.
- **Reproducibility and replay:** record committed transitions, configuration, model evidence, and implementation provenance. Replay compatible recordings without calling model providers again.
- **Read-only browser explorer:** authenticated experiment/run navigation, server-side filtering and pagination, recorded metrics, artifact downloads and lineage, with file and PostgreSQL/MinIO backends.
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

The engine, scenario packs, offline experiments, and both storage backends are implemented and tested. The authenticated read-only browser explorer includes synchronized timeline/state/model inspection, recorded-series charts and descriptive comparison. Saved analyses and execution/fork controls remain deferred. OpenAI-compatible HTTP, OpenRouter and AWS Bedrock adapters are implemented; live-model acceptance and checkpoint-based execution resume remain outstanding; the market is a synthetic research environment rather than a calibrated trading venue.

## UI and model setup

Use `quorum ui init-token`, then `quorum ui start --config config.yaml`; `quorum ui status` and `quorum ui stop` manage the server. `quorum serve` remains available for foreground use. Install the web extra and configure storage first. Deployment settings come from YAML and secrets from `.env`; the default address is loopback port 8000. See [startup commands and configuration](docs/ui-usage.md), [tested phases](docs/ui-implementation.md), [UI design](docs/ui.md), and [storage setup](docs/storage-usage.md).

The current live integration path is [E1 on OpenRouter](docs/e1-openrouter-validation.md),
using `openai/gpt-oss-20b` on Groq. The adapter shares the HTTP transport and
`ModelAdapter` protocol, pins the hosting provider, disables fallback, and enforces
routing price ceilings. Save `OPENROUTER_API_KEY` in the ignored `.env`; see
[`.env.example`](.env.example) for credential names.

From `E:/Programming/agent_swarm`, inspect the five-arm plan without network calls:

```powershell
uv run --directory Quorum --locked --all-extras python -m quorum.experiments.e1.live plan --config configs/e1/e1_openrouter.yaml --stage pilot
```

The guide provides the live execution command with explicit `.env` loading. The
seed-0 recipe plans 254 logical calls with up to two retries each, keeps the
$10/run limit, records failures and
usage, and checks exact offline replay. The v2 prompt clarifies field types;
unused null order IDs normalize only for hold/buy/sell. Both v2 live smoke checks
passed; the latest pilot failed on a provider error and is **not yet accepted**.
[Sanitized diagnostics and bounded retries](docs/model-errors.md) are now implemented;
a new paid pilot has not yet tested them.

For AWS inference, install the `bedrock` extra and follow [Bedrock setup](docs/bedrock.md)
and [staged validation](docs/e1-bedrock-validation.md). Nova Micro and Haiku recipes
remain configured for comparison; AWS account verification/quotas remain unresolved.
Generic gateway budgets limit calls/tokens; the staged runner additionally checks
conservative dollar bounds. These are distinct from provider billing or credit eligibility.

## Documentation

- [Documentation index](docs/README.md)
- [Configuration and CLI](docs/config-reference.md)
- [Backend-based execution and storage setup](docs/storage-usage.md)
- [Creating a scenario pack](docs/creating-a-pack.md)
- [Market functionality](docs/market-agents.md) and [E1 experiments](docs/e1-implementation.md)
- [Storage design](docs/storage-design.md) and [database migrations](db/README.md)
- [UI design](docs/ui.md), [implementation progress](docs/ui-implementation.md), and [original mockups](docs/mockups/README.md)
- [Test guide](docs/end-to-end-tests.md) and [engine/storage acceptance evidence](docs/engine-integration.md#final-acceptance)
