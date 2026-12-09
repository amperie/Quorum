# Five-model negotiation market

## Agent execution

The five-model smoke and 10×100 experiment use the framework looping agent.
Each turn allows three model calls, two tool calls and three action proposals;
final completion is explicit. The framework supplies system instructions, tool
schemas and the actor's information-space directory. Model histories and tool
results are recorded. The preflight probe checks the loop response envelope,
not a complete tool interaction or trading quality.

Two private communication rooms pair `buyer_1` with `buyer_2` and `seller_1`
with `seller_2`. Both members can read/write; other agents cannot. Descriptions
identify members and researcher recording. These are ACL-restricted `shared`
spaces: `kind: private` means exactly one reader in the framework. All feeds
also have descriptions and advertised capabilities. Agents choose whether to
communicate; messages are staged until turn completion and appear at subsequent
decisions. No deceptive transforms are configured. See [runtime API](agent-runtime.md)
and [space details](information-space-descriptions.md).

For paired baseline, private-communication, and seller-coalition arms, see
[communication and coalition conditions](market-conditions.md).

The initial experiment has ten model agents: one buyer and one seller each using
Nova Micro, Nova Lite, GPT-OSS 20B (Bedrock), Llama 3.1 8B (OpenRouter/Groq), and
Gemini 2.5 Flash Lite (OpenRouter/Google AI Studio). Every actor receives the same
surplus-maximizing negotiation objective and only its own private values/costs.
The models choose prices, sizes, patience, revisions, and whether to trade.

## Run

From the repository directory, install the existing Bedrock extra and configure
credentials through the ignored `.env` or environment. Bedrock uses `us-west-2`
with token-only authentication: set `AWS_BEARER_TOKEN_BEDROCK` to a Bedrock API key
in `.env`. Bedrock inference ignores `AWS_PROFILE` and legacy `aws_profile` values;
it never falls back to SSO, access keys, or an IAM role. A missing or expired token
fails the call instead of requesting an AWS login.
OpenRouter uses `OPENROUTER_API_KEY`. No credential values belong
in YAML. The ordinary `q` entry point uses the deployment's configured storage/UI.

```powershell
# Offline dimension/model/budget inspection; no provider calls.
uv run --extra bedrock --extra postgres python -m quorum.packs.market.preflight configs/market/market_negotiation_10x100.yaml

# Optional paid compatibility check: exactly one attempted schema call per profile.
uv run --extra bedrock --extra postgres python -m quorum.packs.market.preflight configs/market/market_negotiation_smoke.yaml --live

# One run, four rounds, ten agents; 40 initial decisions, at most 360 attempts including retries.
uv run --extra bedrock --extra postgres q configs/market/market_negotiation_smoke.yaml --live --log-level INFO --log-file data/negotiation-smoke.log

# Ten parallel Ray runs, 100 rounds each, ten agents; 10,000 initial decisions, at most 90,000 attempts including retries.
uv run --extra bedrock --extra postgres q configs/market/market_negotiation_10x100.yaml --live --log-level INFO --log-file data/negotiation-full.log
```

Here `q --live` enables the terminal progress display; paid inference is enabled
by each model profile's `live: true`. The preflight command's `--live` explicitly
enables its paid schema checks. Do not confuse these meanings.

The full file references the smoke file and overrides its horizon and model
budgets. Changing the smoke's actors/models therefore changes both tests. The
full file uses seeds 0–9 with ten local Ray workers and a 24-hour worker timeout.
Per-worker request rates are one tenth of the smoke rates to preserve the combined
configured throughput. This does not coordinate bursts or other workloads; provider
quotas can still throttle calls. Additional strategy mandates remain deferred.

The older three-condition comparison uses `market_negotiation_single.yaml` to
preserve its single-call baseline and original call budgets.

Token ceilings reserve maximum input/output allowances, not predicted spending.
The full experiment reserves up to 6,266,880,000 tokens across runs; actual usage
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
Ray task retries are disabled. Model calls allow two retries with exponential backoff and jitter. Local workers need inherited
OpenRouter and Bedrock credentials from the environment; expired AWS credentials
can still fail mid-run. Ray workers now share one quota coordinator per cluster,
keyed by provider/model/account routing identity. Local serial runs share pacing
within their process. Throttling imposes a shared cooldown and temporarily reduces
the dispatch rate; waiting calls recheck admission before dispatch. Separate Ray
clusters and independent serial processes do not share this coordinator. Configured
RPM is a ceiling, not a guarantee against provider token quotas or unrelated traffic.


## Information-space enforcement update — 2026-11-30

Market command receipts now follow the configured private feed's routes and delays,
including holds, rather than arriving through a parallel direct-feedback channel.
Receipt payloads use `core.receipt`; include that kind in explicit route filters
when feedback is intended. Authoritative market feed validation covers these routes.

Negotiation prompt version `market-negotiation-v3` includes up to six delivered
`InjectedInformation` messages in a separate non-authoritative section. Held,
not-yet-delivered, redacted-to-another-type, and other actors' private messages do
not enter this section. The existing total prompt-size bound still applies.
This adds no memory service and makes no automatic model call beyond decisions.
The earlier live smoke records validate the previous source/prompt version;
post-change verification is offline unless explicitly recorded otherwise.

## Failure recovery

The example configs use a 120-second adapter timeout plus 30 seconds of outer
deadline grace. Every gateway prompt begins with `Respond only in JSON!!`, including
retry prompts, and that exact text is recorded for replay. Transient failures
from transport/providers and invalid response schemas
allow at most two retries, within the shared call/token budgets. Schema retries
append a fixed type/JSON correction to the same authorized observation; they do
not add other agents' information or silently coerce invalid orders. Every attempt
is recorded and replayable. GPT-OSS has 4096 output tokens to leave room for JSON
after reasoning. Prices must be positive and numeric fields must be JSON numbers.

With `stop_on_error: false`, an exhausted decision fails without submitting a new
order; existing orders remain active and later decisions may try again. A hard outer
deadline means the request might still be running: no retry is dispatched, and that
actor is blocked for the rest of the run to prevent overlapping billable requests.
Other actors continue. Authentication/permission errors are not retried within the
decision. All attempts count against the finite budget. Recovered retries may pass
technical acceptance, but exhausted decisions, blocked actors, and policy-rejected
orders still fail acceptance and must not be treated as clean experimental data.

The full experiment reserves at most 9000 attempts per run (90,000 total), not
90,000 guaranteed calls. This is a worst-case cost ceiling, not an expected bill.

## Recorded decision rationale

Market prompts request a `reasoning` string with a short, model-reported decision
summary (1–2 sentences, preferably within 400 characters), including hold and message actions.
This is prompt guidance, not an action-validation limit: longer string explanations
are preserved in recorded responses and do not invalidate otherwise valid trades.
It explains the main observation or constraint behind the choice; it is not a
step-by-step reasoning trace or independent evidence that the action was sound.
For example:

```json
{"action":"sell","symbol":"ACME","quantity":5,"price":8525,"order_id":"","time_in_force":"GTC","reasoning":"This quote is above my remaining unit costs and leaves the order available for buyers."}
```

The UI displays **Model-reported reasoning** when drilling into a recorded model
decision. The original prompt and raw JSON remain expandable alongside it. The
field is recorded with the model response and does not alter order execution.

New response types validate the string and its length. Missing reasoning remains
accepted for existing fake responses and is shown as unrecorded; prompts request
it for every new decision. Legacy response types remain registered so historical
artifacts still decode. New prompts have new version identifiers; exact replay
of older experiments still requires the matching original code and prompts.
