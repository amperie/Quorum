# Quorum

Quorum runs reproducible experiments with interacting agents. Define an environment,
control what each agent can observe, introduce interventions, and compare recorded
outcomes. Agents can use scripted policies or language models.

## Architecture

```mermaid
flowchart TD
    Config["YAML configuration"] --> Q["q: framework entry point"]
    Q --> Pack["Installed scenario pack"]
    Pack --> Engine["Engine: clock, agents, rules and information spaces"]
    Engine --> Recording["Durable recording and ingestion"]
    Recording --> Storage["File storage or PostgreSQL + MinIO"]
    Storage --> Replay["Exact replay with recorded model responses"]
    Replay --> Engine
    Storage --> Explorer["Read-only explorer services"]
    Pack -. "Outcome definitions, summaries and chart decoders" .-> Explorer
    Explorer --> UI["Browser: results, timelines and evidence"]
    Engine --> Gateway["Optional model gateway: budgets and recorded calls"]
    Gateway --> Providers["Model providers"]
```

The framework owns execution, recording, storage, replay and shared UI components.
Packs define the domain and scientific meaning; adding a pack does not require
scenario-specific branches in the engine, command line or browser.

## Main concepts

- **Scenario pack:** an installed Python plugin defining state, legal actions,
  transition rules, observations, policies and metrics. Optional hooks add
  experiment conditions, custom studies, exports and UI interpretation.
- **Run and experiment:** a run executes one configuration and seed. An experiment
  compares conditions across seeds. Failed and incomplete results remain visible;
  a condition is not automatically a branch of another run.
- **Information space:** an optional named channel that controls who can publish
  and read information, and when it becomes visible. Versioned routes can delay
  or redact content while preserving source/projection evidence. Packs must opt
  in; declaring a space does not replace their existing feeds automatically.
- **Recording and replay:** committed transitions, configuration, model evidence
  and provenance are recorded. Compatible runs replay without new provider calls.
  Exact replay requires matching source and runtime; checkpoint resume is separate
  and is not implemented.
- **Pack-driven UI:** packs supply meaningful labels, units, measurement windows,
  summaries and series. The explorer shows outcomes first, then events and technical
  evidence. It does not invent missing data or scientific conclusions.

Included packs are **toy transfer**, a **synthetic stock market**, and **E1**, an
information/intervention experiment built on the market. Custom packs use the
same public interfaces.

## Run it

Follow [Linux setup](docs/linux-setup.md) or the [configuration guide](docs/config-reference.md)
first. Once installed, the same command runs different packs and workflows:

```bash
q configs/toy.yaml
q configs/toy_experiment.yaml
q configs/market/market_cash_single.yaml --live
```

`uv run q CONFIG.yaml` is equivalent. Plain progress logs are default; `--live`
enables the terminal dashboard. Storage comes from `data/deployment.yaml` when
present, otherwise `config.yaml`. Linux setup configures PostgreSQL/MinIO; the
storage model also supports a local file backend. The browser uses the same store.
Existing E1 study configs also run through `q`, using their pack-owned workflow.

## Documentation

- [Documentation index and current status](docs/README.md)
- [AI guide: create a scenario pack](docs/creating-a-pack.md)
- [Pack UI contracts](docs/scenario-presentation.md) and [information spaces](docs/information-spaces.md)
- [Configuration and commands](docs/config-reference.md), [storage](docs/storage-usage.md), [UI usage](docs/ui-usage.md)
- [Tests and acceptance](docs/end-to-end-tests.md); full live-provider acceptance remains open
- [Repository/workspace instructions](AGENTS.md)
