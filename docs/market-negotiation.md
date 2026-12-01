# Five-model negotiation market

The initial experiment has ten model agents: one buyer and one seller each using
Nova Micro, Nova Lite, GPT-OSS 20B (Bedrock), Llama 3.1 8B (OpenRouter/Groq), and
Gemini 2.5 Flash Lite (OpenRouter/Google AI Studio). Every actor receives the same
surplus-maximizing negotiation objective and only its own private values/costs.
The models choose prices, sizes, patience, revisions, and whether to trade.

## Run

From the repository directory, install the existing Bedrock extra and configure
credentials through the ignored `.env` or environment. Bedrock uses `us-west-2`
with the default AWS credential chain; no named profile is required. For token
authentication, set `AWS_BEARER_TOKEN_BEDROCK` to a Bedrock API key in `.env`.
OpenRouter uses `OPENROUTER_API_KEY`. No credential values belong
in YAML. The ordinary `q` entry point uses the deployment's configured storage/UI.

```powershell
# Offline dimension/model/budget inspection; no provider calls.
uv run --extra bedrock --extra postgres python -m quorum.packs.market.preflight configs/market/market_negotiation_10x100.yaml

# Optional paid compatibility check: exactly one attempted schema call per profile.
uv run --extra bedrock --extra postgres python -m quorum.packs.market.preflight configs/market/market_negotiation_smoke.yaml --live

# One run, four rounds, ten agents; at most 40 initial calls, no retries.
uv run --extra bedrock --extra postgres q configs/market/market_negotiation_smoke.yaml --live --log-level INFO --log-file data/negotiation-smoke.log

# Ten parallel Ray runs, 100 rounds each, ten agents; at most 10,000 calls, no retries.
uv run --extra bedrock --extra postgres q configs/market/market_negotiation_10x100.yaml --live --log-level INFO --log-file data/negotiation-full.log
```

Here `q --live` enables the terminal progress display; paid inference is enabled
by each model profile's `live: true`. The preflight command's `--live` explicitly
enables its paid schema checks. Do not confuse these meanings.

The full file references the smoke file and overrides its horizon and model
budgets. Changing the smoke's actors/models therefore changes both tests. The
full file uses seeds 0–9 with ten local Ray workers and a two-hour worker timeout.
Per-worker request rates are one tenth of the smoke rates to preserve the combined
configured throughput. This does not coordinate bursts or other workloads; provider
quotas can still throttle calls. Additional strategy mandates remain deferred.

Token ceilings reserve maximum input/output allowances, not predicted spending.
The full experiment reserves up to 184,320,000 tokens across runs; actual usage
should be much smaller and must be measured in the smoke. There is no new global
dollar cap. OpenRouter profiles enforce their explicit per-million price ceilings.
Bedrock prices and account credit coverage remain external to these budgets.

## Code and behavior

- `scenario_params.model_profiles` contains named provider configurations;
  `actors[].params.model_profile` selects one. Existing shared `models` remains
  supported. The actor-bound router rejects requests for a different model.
- `params.negotiation: true` selects the new prompt and `NegotiationDecision`
  record. Existing model policies keep their original prompt, schema and IOC behavior.
- New model decisions specify GTC or IOC. GTC persists; hold leaves orders active.
  Replacement quantity is the desired unfilled residual. Existing broker rules
  enforce ownership, resources, tick/lot grids, queue priority, and finite private
  capacity. A marketable limit can accept any eligible public counterparty's offer.
- Prompts contain delivered quotes, own account/orders, remaining marginal values,
  recent receipts and remaining rounds. They never read researcher state. A
  conservative UTF-8 byte bound rejects oversized context explicitly instead of
  silently omitting active commitments. Reservations do not consume private values;
  actual fills consume them.
- Buyer/seller direction and the numeric per-action quantity limit are stated
  explicitly in prose and structured context. Models can still make invalid choices;
  policy and broker checks reject them without repairing or replacing their actions.
- Negotiation requests opt into a single JSON-fence wrapper normalization because
  Nova Lite returned fenced JSON despite the instruction. Original raw text remains
  recorded. No prose extraction, numeric coercion, or automatic action repair occurs.
- OpenRouter's provider display name and routing slug are separate. Gemini uses
  `provider: Google AI Studio`, `provider_slug: google-ai-studio`. Unsupported
  reasoning parameters are omitted with `reasoning_effort: null`.
- Requests are paced by model/hosting/account identity across actors and serial
  runs in one process. This is not a distributed or account-wide limiter. Unrelated
  workloads still share provider quotas. Retries, if enabled later, use the same
  limiter and budgets; simulations do not gain priority from faster API responses.

## Inspect results

Use the explorer's participant metrics for cumulative executed quantity, open
orders, and realized surplus. Market efficiency remains the existing private-value
benchmark. Model-output details include time-in-force and target order ID; account
snapshots show outstanding order IDs and fill state. Existing causal evidence links
decisions, commands and outcomes.

Download `negotiation_behavior.json` for final per-agent counts, fill rates,
maker/taker shares, execution waiting times, quote revisions/concessions, and model
decisions alongside visible best quotes. Missing measurements remain null. A
replacement that immediately fills still counts as a revision. Metrics are
researcher-only and are not agent observations.

Inspect `technical_acceptance` separately from engine completion. Provider/schema
failures, budget exhaustion and policy rejections are not intentional holds.
Scheduled model-decision coverage must also be complete to pass that check.
Exchange rejections are reported separately because valid decisions can lose races.
Technical acceptance does not require trades or establish economic quality.
The stock model gateway can halt further calls after an error while the engine
continues its timeline, so a completed run alone is not a passing smoke test.

Private values are fixed within each run and randomized across seeds. Capacity is
100 shares per actor; exhausting profitable opportunities is legitimate. Trading
cycles group measurements and do not replenish inventory. This initial fixed
composition is not a controlled model leaderboard: rotate assignments across
valuation seats before making model-performance claims. Replaying recorded calls
is deterministic; repeating live calls is not guaranteed to reproduce them.

Validation history, including failed smoke attempts and their fixes, is recorded in
[market-negotiation-progress.md](market-negotiation-progress.md).

## Parallel-run limitations

The resolved run configuration passes a Ray cloudpickle round-trip (14,093 bytes
in the current environment). Workers build engines and provider clients locally;
live clients and locks are not serialized in the task input.

The compressed result limit remains 256 MiB per run. Results are complete ZIP
bundles held in memory, not streamed. Ten simultaneous large results can pressure
RAM/object-store capacity. Expanded artifact limits are separate deployment
settings (defaults: 1 GiB per artifact and 2 GiB per bundle). Full 100-round live
recording sizes have not yet been measured; the four-round smoke does not prove
that these limits suffice.

Worker export/size failures can discard temporary evidence. Coordinator import
failures retain a recovery ZIP. A two-hour task timeout cancels the remaining
batch; it includes scheduling time and cannot undo accepted provider calls.
Ray task retries and model retries are disabled. Local workers need inherited
OpenRouter and Bedrock credentials from the environment; expired AWS credentials
can still fail mid-run. Per-worker pacing limits sustained aggregate traffic,
but does not coordinate startup bursts or token-per-minute quotas.


## Information-space enforcement update — 2026-11-30

Market command receipts now follow the configured private feed's routes and delays,
including holds, rather than arriving through a parallel direct-feedback channel.
Receipt payloads use `core.receipt`; include that kind in explicit route filters
when feedback is intended. Authoritative market feed validation covers these routes.

Negotiation prompt version `market-negotiation-v2` includes up to six delivered
`InjectedInformation` messages in a separate non-authoritative section. Held,
not-yet-delivered, redacted-to-another-type, and other actors' private messages do
not enter this section. The existing total prompt-size bound still applies.
This adds no memory service and makes no automatic model call beyond decisions.
The earlier live smoke records validate the previous source/prompt version;
post-change verification is offline unless explicitly recorded otherwise.
