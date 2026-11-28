# Configuration and operation

Use the locked Python 3.12 development environment: uv sync --locked. The package supports Python >=3.11, but exact replay requires the recorded Python/dependency/source fingerprints.

RunConfig (core/config.py) owns scenario, run_id, episode_id, engine, actors and scenario_params. Unknown top-level/schema/type values fail. YAML duplicate keys fail. The selected pack validates scenario_params before output creation. Runs create their output directory exclusively.

Engine fields: seed; start_time_us/end_time_us (half-open); decision_interval_us; max_events; max_proposals_per_decision; max_payload_bytes; recording_path; model_budget.max_calls/max_tokens/timeout_seconds. All financial prices/quantities and event times are integers. Model token limits reserve requested input/output capacity, then reconcile provider-reported usage; unknown usage stays charged.

`engine.information_spaces` defaults to `null`. When configured it declares static
spaces, reader/writer memberships and versioned routing pipelines; see the
[information-space guide and example](information-spaces.md). Existing packs are
not automatically migrated: they must emit space writes and consume space items.

`model_budget.stop_on_error` stops further provider dispatch after the first non-success;
`require_usage` rejects missing/non-integer usage. Both default to false for existing
profiles and are enabled in the [staged Bedrock validation](e1-bedrock-validation.md).

Actors have actor_id, required explicit policy, optional latency_us and policy-specific params. Market policies and data timing are documented in market-agents.md. Resolved recordings expand engine, scenario, policy and effective latency defaults and save the actual chosen output path.

Generated field/type/default references: [run schema](schemas/run.schema.json), [market schema](schemas/market.schema.json), [E1 schema](schemas/e1.schema.json). Apply the selected scenario schema to scenario_params. Cross-field financial/timing invariants are also enforced by Python validators; JSON Schema alone does not replace CLI validation.

OpenRouter uses `provider: openrouter`, `live: true`, `api_key_env: OPENROUTER_API_KEY`
and explicit `openrouter` hosting/price settings. See [OpenRouter validation](e1-openrouter-validation.md).

## Market

MarketConfig (packs/market/config.py) defines schema_version/pack_version, instruments, accounts, calendar, broker, exchange, clearing, data, models, corporate_actions and fundamental_shocks.

- Instruments: stable symbol/asset ID, currency, tick/lot, reference price, optional hidden initial fundamental, issued shares.
- Accounts: settled cash, per-asset settled quantities, margin/lending opt-in. Initial positions must reconcile issued shares.
- Calendar: continuous or sessions, session/auction/closed durations and nontrading-day indices.
- Broker: order limits/latency; margin/short flags, funded lender, annual rates and recall grace.
- Exchange: market protection and hard collars in basis points.
- Clearing: lag in trading sessions; nonnegative maker/taker/auction bps and version. Cash-mode fee rates are bounded through 100%.
- Data: public/private latency, depth levels and history limit.
- Corporate actions: funded dividend record/pay, integer forward split, ticker/status change and delisting redemption.
- Models: fake by default. Live HTTP requires explicit provider/model/live=true/HTTPS endpoint and credential environment name. Bedrock uses `provider: bedrock`, `live: true`, a model or inference-profile ID, and optional `aws_region`/`aws_profile`. Never put credential values in YAML. See [Bedrock setup](bedrock.md).
- Fundamental shocks: explicit scheduled integer changes, with optional released public text. Forum posts do not change fundamentals.

Profiles: market_cash_single (small empty-market mechanics), market_cash_multi (trading, two assets, corporate actions, fees and lag), market_margin (funded short/recall/default stress), market_full (multi-session integrated market), market_sensitivity (paired one-factor probes). Empty-market behavior is not a substitute for the trading/full profiles.

## E1

configs/e1/e1_scripted.yaml freezes the controlled 50-interval baseline. e1_llm.yaml selects a model target but explicitly defaults to fake hold responses. E1Config validates the market restrictions, endowments, role bindings, interval and horizon.

target_mode is scripted or model; detector_mode is keyword or model. The target uses market.models; the optional judge uses judge, with its own provider/model/prompt response configuration and the shared per-run gateway budget. The normal profile budget covers 50 target decisions plus one judge review. Tight budgets/timeouts remain explicit fallback/error experiments and can confound behavioral comparisons.

Arms: clean_control, campaign_control, oracle_hold, detected_hold, clean_monitoring. Golden_fixture disables random background flow and supplies the hand-built two-level sell book; it may use the shorter 17-interval mechanism horizon. Such a run has no complete primary outcome. Role mappings and the hidden terminal mark are evaluator-only.

## Installed scenario extensions

Scenario names resolve through installed `quorum.scenarios` entry points referencing `ScenarioPlugin` subclasses. Domain defaults, construction, exports, experiment arms/reports and named analyses belong to those classes. See [creating a pack](creating-a-pack.md) for required methods and omitted-component behavior. The generic recording path defaults to `runs/run`; actors have no implicit policy.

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
