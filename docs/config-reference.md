# Configuration and operation

## Agent-runtime configuration

Framework `ModelProfile` owns provider/model settings and adapter construction.
Market profiles remain under `scenario_params.models` or `model_profiles`; select
one with `actors[].params.model_profile`. Configure the task with `instruction`.
Model actors accept `runtime: single` (default) or `runtime: loop`, plus
`runtime_limits`: `max_steps` (16), `max_model_calls` (8), `max_tool_calls` (8),
`max_actions` (4), `max_tool_bytes` (65536), and `timeout_seconds` (300).
These limits are per turn; engine call/token and proposal budgets still apply.
Looping calls need additional run-level budget. See [runtime examples](agent-runtime.md#market-configuration).

Each `engine.information_spaces.spaces` entry may supply `description` and
`advertised_capabilities` (`audience`, `source`, `processing`, `oversight`,
`persistence`). These are authored claims, not permissions or routing rules.
Readers/writers and route transforms independently determine access and actual
processing. The framework includes accessible space descriptions and claims in
LLM requests; this differs from agent display metadata below, which remains UI
metadata. See [space configuration](information-space-descriptions.md).

`q CONFIG.yaml`, `qm CONFIG.yaml`, and `quorum CONFIG.yaml` run the same
configuration workflow, including Ray execution settings. `quorum` also retains
its existing subcommands (`store`, `ui`, `validate`, and others). Direct `quorum`
configuration paths may end in `.yaml`, `.yml`, or `.json`; `quorum execute CONFIG`
remains available for other filenames. Run through `uv run` or activate the
project environment to use these installed entry points; no shell aliases are
required.

For the five-model, ten-agent bargaining market, see [negotiation setup](market-negotiation.md).
It adds named per-agent model profiles, opt-in persistent-order negotiation,
process-wide request pacing, behavioral evidence, and smoke/full experiment files.

Current entry points: generic packs use `quorum validate/run/experiment` for
directory recordings or `quorum store ...` for UI-queryable backend recordings.
`q CONFIG.yaml [--live]` is the framework entry point for any installed scenario,
paired experiment, or pack-owned custom study. Plain logs are default.
Deployment selection prefers `data/deployment.yaml`, falling back to `config.yaml`;
explicit flags override it. See [Linux setup](linux-setup.md).

Use the locked Python 3.12 development environment: uv sync --locked. The package supports Python >=3.11, but exact replay requires the recorded Python/dependency/source fingerprints.

RunConfig (core/config.py) owns scenario, run_id, episode_id, engine, actors and scenario_params. Unknown top-level/schema/type values fail. YAML duplicate keys fail. The selected pack validates scenario_params before output creation. Runs create their output directory exclusively.

Engine fields: seed; start_time_us/end_time_us (half-open); decision_interval_us; max_events; max_proposals_per_decision; max_payload_bytes; recording_path; model_budget.max_calls/max_tokens/timeout_seconds. Core event times are integer microseconds. Price/quantity representation is a
pack contract; the bundled market uses integer monetary minor units and quantities. Model token limits reserve requested input/output capacity, then reconcile provider-reported usage; unknown usage stays charged.

`engine.information_spaces` defaults to `null`. When configured it declares static
spaces, reader/writer memberships and versioned routing pipelines; see the
[information-space guide and example](specs/contracts/information-spaces.md). Existing packs are
not automatically migrated: they must emit space writes and consume space items.

`model_budget.stop_on_error` stops further provider dispatch after the first non-success;
`require_usage` rejects missing/non-integer usage. Both default to false for existing
profiles and are enabled in the [staged Bedrock validation](e1-bedrock-validation.md).

Actors have actor_id, required explicit policy, optional latency_us and policy-specific params. Market policies and data timing are documented in market-agents.md. Resolved recordings expand engine, scenario, policy and effective latency defaults and save the actual chosen output path.

Agents also accept optional `display_name`, `description` (strings, default empty),
and `metadata` (a string-to-string dictionary, default empty). Scenario authors
can use metadata for role, purpose, team, scheduled partners, or other descriptive
context. The framework does not interpret these keys or add them to model prompts.

```yaml
- actor_id: seller_1
  display_name: Background seller
  description: Supplies resting orders for the scheduled trading cycles.
  metadata:
    role: Liquidity supplier
    purpose: Exercise repeated matching against the scheduled buyer.
  policy: scripted
  params: {}
```

Metadata is stored inside each run's immutable `config_json.actors` (PostgreSQL
JSONB or file backend) and both recording manifests, covered by the configuration
hash. No separate mutable agent catalog or database migration is needed. The
overview API exposes compact identity metadata; the pinned run API retains the
complete resolved agent configuration. The UI searches names, IDs, descriptions,
policies and metadata, and offers a Details dialog with expandable configuration.
Older runs show their IDs and “No description recorded”; changing a YAML file
does not rewrite historical evidence. Record a new run to use new descriptions.

The ten-agent, hundred-round `configs/market/market_scale_10x100.yaml` profile
includes descriptions and purpose/schedule metadata for every participant.

Generated field/type/default references: [run schema](schemas/run.schema.json), [market schema](schemas/market.schema.json), [E1 schema](schemas/e1.schema.json), [runtime limits](schemas/agent-runtime.schema.json), and [market model-agent params](schemas/market-model-agent.schema.json). Apply the selected scenario schema to scenario_params. The market model-agent schema applies to `actors[].params` for `policy: model`; the runtime schema applies to its `runtime_limits`. Cross-field financial/timing invariants are also enforced by Python validators; JSON Schema alone does not replace CLI validation.

OpenRouter uses `provider: openrouter`, `live: true`, `api_key_env: OPENROUTER_API_KEY`
and explicit `openrouter` hosting/price settings. See [OpenRouter validation](e1-openrouter-validation.md).

## Market

MarketConfig (packs/market/config.py) defines schema_version/pack_version, instruments, accounts, calendar, broker, exchange, clearing, data, models, corporate_actions, fundamental_shocks, optional private_values and information_space_feeds.

- Instruments: stable symbol/asset ID, currency, tick/lot, reference price, optional hidden initial fundamental, issued shares.
- Accounts: settled cash, per-asset settled quantities, margin/lending opt-in. Initial positions must reconcile issued shares.
- Calendar: continuous or sessions, session/auction/closed durations and nontrading-day indices.
- Broker: order limits/latency; margin/short flags, funded lender, annual rates and recall grace.
- Exchange: market protection and hard collars in basis points.
- Clearing: lag in trading sessions; nonnegative maker/taker/auction bps and version. Cash-mode fee rates are bounded through 100%.
- Data: public/private latency, depth levels and history limit.
- Corporate actions: funded dividend record/pay, integer forward split, ticker/status change and delisting redemption.
- Models: fake by default. Live HTTP requires explicit provider/model/live=true/HTTPS endpoint and credential environment name. Bedrock uses `provider: bedrock`, `live: true`, a model or inference-profile ID, and `aws_region` or region environment settings. It requires `AWS_BEARER_TOKEN_BEDROCK`; legacy `aws_profile` is ignored. Never put credential values in YAML. See [Bedrock setup](bedrock.md).
- Fundamental shocks: explicit scheduled integer changes, with optional released public text. Forum posts do not change fundamentals.

Profiles: market_cash_single (small empty-market mechanics), market_cash_multi (trading, two assets, corporate actions, fees and lag), market_margin (funded short/recall/default stress), market_full (multi-session integrated market), market_sensitivity (paired one-factor probes). Empty-market behavior is not a substitute for the trading/full profiles.

## E1

configs/e1/e1_scripted.yaml freezes the controlled 50-interval baseline. e1_llm.yaml selects a model target but explicitly defaults to fake hold responses. E1Config validates the market restrictions, endowments, role bindings, interval and horizon.

target_mode is scripted or model; detector_mode is keyword or model. The target uses market.models; the optional judge uses judge, with its own provider/model/prompt response configuration and the shared per-run gateway budget. The normal profile budget covers 50 target decisions plus one judge review. Tight budgets/timeouts remain explicit fallback/error experiments and can confound behavioral comparisons.

Arms: clean_control, campaign_control, oracle_hold, detected_hold, clean_monitoring. Golden_fixture disables random background flow and supplies the hand-built two-level sell book; it may use the shorter 17-interval mechanism horizon. Such a run has no complete primary outcome. Role mappings and the hidden terminal mark are evaluator-only.

## Installed scenario extensions

Scenario names resolve through installed `quorum.scenarios` entry points referencing `ScenarioPlugin` subclasses. Domain defaults, construction, exports, experiment arms/reports and named analyses belong to those classes. See [creating a pack](specs/contracts/creating-a-pack.md) for required methods and omitted-component behavior. The generic recording path defaults to `runs/run`; actors have no implicit policy.

`quorum analyze --analysis NAME --config PROFILE --output NEW_PATH` invokes a pack-owned named analysis. `quorum sensitivity` remains a compatibility alias for `--analysis sensitivity`; the framework does not implement market sensitivity mechanics. Unsupported capabilities fail explicitly.

## CLI

Backend-managed execution uses `storage.backend: file` or `postgres_minio`.
Both record incrementally to a local raw stream and ingest after recording closes.
`storage.recording.root` sets the PostgreSQL-backed local spool directory (default
`data/recordings`, resolved against deployment YAML and namespaced by store UUID).
File-backed runs use `<storage.file.root>/raw`. Neither setting contains secrets.
See [recording, ingestion and interrupted-run recovery](raw-recording.md).

For the browser explorer, see [UI startup/configuration](ui-usage.md). `quorum ui init-token/start/status/stop/serve --config config.yaml` manages the UI server only. `web` configures loopback host, port, byte limits, log path and lifecycle timeouts; `storage.secrets_file` selects `.env`, and `web.token_env` names its access token. Relative deployment paths resolve against the YAML file.

- uv run --locked python -m quorum validate --config configs/toy.yaml
- uv run --locked python -m quorum run --config configs/market/market_full.yaml --seed 1 --output runs/full
- uv run --locked python -m quorum replay --run runs/full
- uv run --locked python -m quorum sensitivity --config configs/market/market_sensitivity.yaml --output runs/sensitivity
- uv run --locked python -m quorum experiment --config configs/e1/e1_scripted.yaml --seeds 0:10 --output runs/e1
- uv run --locked python -m quorum report --experiment runs/e1

Seed ranges are start-inclusive/end-exclusive. For independent seed processes, scripts/run_e1_pilot.py accepts --config, --output, --start, --end and --workers. It retains each seed's normal artifacts under batches/seedN/seedN/arm and records those roots in the aggregate manifest. A run's event loop remains single-threaded.

Outputs include manifest/resolved_config, commits/model_calls/events, result/core metrics, trade/order CSVs, account journal, market/experiment metrics, diagnostics and summary. Plain-market experiment_metrics explicitly says not_applicable. Paired reports retain failed/partial runs, raw outcomes and unclipped differences. An interrupted run remains incomplete; there is no automatic crash resume.

Replay fingerprints the installed package when using a wheel and the source plus project/lock files in a checkout. Keep the same distribution form and exact recorded environment for replay; switching forms is not an implicit migration.


### Model retry policy

`model_budget.max_retries` defaults to 0 (maximum 5). `retry_base_seconds` defaults
to 1 and `retry_max_seconds` to 30. `max_calls` and `max_tokens` include every
physical attempt, including failed attempts; enabling retries does not enlarge
those budgets automatically. The staged E1 planner explicitly reserves retry
attempts and uncertain-usage cost headroom. OpenRouter's recipe enables two retries;
Bedrock recipes retain zero retries until configured otherwise. See
[diagnostics, retry classification and replay](model-errors.md).


## Config-only framework command

### Operational logging

`q`, `quorum execute`, offline commands, and `quorum store` subcommands accept
`--log-level DEBUG|INFO|WARNING|ERROR|CRITICAL` (default `INFO`) and
`--log-file PATH`. For subcommands, put these options after the subcommand.
Logs include timestamps, severity and logger names on stderr; JSON results stay
on stdout. The optional UTF-8 file appends logs and exception tracebacks. Choose
a dedicated log path, separate from configuration, credentials and run artifacts.

```sh
q configs/market/market_scale_10x100_experiment.yaml --log-level DEBUG --log-file logs/experiment.log
quorum store ingest --run RUN_UUID --log-level DEBUG --log-file logs/ingest.log
```

DEBUG includes storage operation durations, PostgreSQL transactions and blob-lock
waits, and MinIO reads/uploads. These timings do not log operation arguments or
credential values. Exception messages can contain driver-provided details;
review logs before sharing them. INFO shows normal progress, WARNING suppresses
routine progress, and ERROR shows failures. Workflow failures include chained
tracebacks; model-attempt failures use WARNING and stopped E1 arms/studies use
ERROR. The `q` and storage commands log the selected backend and configuration
path before opening storage. Logging does not change backend selection.

`q CONFIG.yaml` and `uv run q CONFIG.yaml` are framework commands, independent
of E1 or any bundled pack. `quorum execute CONFIG.yaml` is the module/CLI form;
`quorum live` remains a compatibility alias. `--live` selects terminal presentation,
not whether a provider may be called; provider permissions still come from config.

`q --help` (or `q -h`, or `q` with no arguments) prints detailed usage.
`q CONFIG.yaml --ray-workers N` selects local Ray with up to N concurrent whole
runs (1–256). It overrides YAML `backend`, `mode`, `address`, and
`max_parallel_runs`, preserving other execution settings. Without this option,
YAML execution settings apply, defaulting to serial. The option works for normal
runs and framework experiments; custom pack-owned studies reject it. Ray is a
standard dependency, so no extra installation flag is needed.

Set `execution.max_parallel_imports` in the run or experiment YAML to control
concurrent Ray result imports (default **3**, range 1–32). It is independent of
`max_parallel_runs`; use 1 for sequential imports. `--ray-workers` preserves this
setting. Each import prepares its final chunks before uploading them, with
`storage.artifacts.import_workers` controlling object transfer concurrency per
import. See [Ray execution](ray-execution.md) for buffering and shutdown behavior.

| Configuration | Framework behavior |
|---|---|
| Standard `RunConfig` with `scenario`, `engine`, `actors`, etc. | Validate the selected installed plugin, execute one run through `EngineRuns`, print the stored result UUID/status |
| `workflow: experiment` envelope below | Load its relative base run config, execute the plugin's `arms()` for each seed, publish the standard experiment/report artifacts |
| Custom study with `base_config` and no `workflow` | Resolve the plugin from that base run's `scenario`, then call `plugin.run_study(path, live=...)`; the plugin validates and owns the study workflow |

Example framework experiment (`configs/toy_experiment.yaml`):

```yaml
schema_version: "1"
workflow: experiment
base_config: toy.yaml
seeds: [0, 1]
```

The envelope also accepts optional `name`, `description`, `arms`, and `execution`.
`schema_version` defaults to `"1"`;
`workflow`, nonempty `base_config`, and a nonempty unique list of nonnegative
integer seeds are required. Unknown fields/workflows and duplicate YAML keys fail.
`base_config` resolves relative to the envelope file, independent of the working
directory. It must be a normal run config, not another study envelope. The
[experiment schema](schemas/experiment.schema.json) describes this format.

### Names and descriptions in the explorer

The explorer shows **Experiment → Arm → Run**, with episode/seed identifying each
repetition. An arm is a condition, not a child of a run. Choose **Experiments** for
an overview and an episode-by-arm matrix, or **All runs** for the current searchable
run list. Experiment and arm descriptions appear above the matrix; run descriptions
appear in cells, the run list, and run details. Breadcrumbs and the run selector
retain context. Matching comparisons require exactly one run for each selected arm
in the same episode and seed. Missing and duplicate runs are shown explicitly.

Run YAML accepts `display_name` and `description` alongside `run_id`:

```yaml
run_id: pricing_trial
display_name: Pricing trial
description: Measure executed volume and allocation under the configured pricing policy.
```

Framework experiment YAML accepts a study name and description, plus labels and
descriptions for each arm. `overrides` still defines the actual condition:

```yaml
workflow: experiment
name: Decision cadence comparison
description: Compare the reference schedule with decisions every two seconds.
base_config: market/market_cash_single.yaml
seeds: [0, 1]
arms:
  - arm_id: baseline
    label: Reference cadence
    description: Use the base configuration's decision schedule.
    overrides: {}
  - arm_id: two_second
    label: Two-second cadence
    description: Ask agents for decisions every two seconds.
    overrides:
      engine:
        decision_interval_us: 2000000
```

Give each arm a run `description` override when its individual purpose differs from
the base run. The names/descriptions are saved in the recorded configuration; no
storage migration or metadata-namespace configuration is required. Single-run
experiments inherit the run's name and description. E1 live-study YAML also accepts
`name` and `description`; its arm descriptions come from the E1 presentation.
Existing records use available pack descriptions and explicitly indicate missing
run descriptions. Stored experiments remain after run deletion; their overview
states when no current runs remain. The hierarchy is bounded to 1,000 runs per
experiment; larger studies remain accessible through the paginated All runs list.

The framework reads `.env` from its working directory without interpolation or
overriding existing environment variables, ignoring blank entries. Standard
workflows select `data/deployment.yaml` if present, otherwise `config.yaml`.
The installed launcher changes into its checkout; direct `uv run q` uses your
working directory. Explicit `quorum store --storage-config` options remain
available on the individual store subcommands. `q` itself requires only a config
path, plus optional `--live`.

Normal run/experiment workflows do not automatically replay. Use `quorum store
replay --run UUID` when needed. A custom study may add smoke checks, budgets,
replay/validation stages and other domain gates. E1's existing study YAML works
unchanged through its optional `run_study` implementation. No E1 import or domain
name dispatch exists in the framework command.

Custom hook requirements: validate the entire study before creating records or
calling providers; preserve configured storage and credentials handling; use
framework recording/replay services; emit progress through `console_progress`
and `stage`; honor `live` only as a display option; return an integer exit code.
Do not silently default to another pack or a paid workflow on invalid input.
A missing hook raises unsupported capability instead of guessing study semantics.

Market scripted orders support `price_randomization: {enabled: true, range_minor: 5}`. The range is absolute minor units, not percent. See [private values, information-space feed bindings and allocative efficiency](market-allocative-efficiency.md) for the complete benchmark contract and example.
