# Continuous customer-demand market

The fixed buyer/seller scenario remains the baseline. The new scenario gives every
agent cash and both ENERGY and MATERIALS, with permission to buy and sell either.
Its purpose is recurring useful exchange, not mandatory trading.

## Configuration and execution

- `configs/market/market_continuous_smoke.yaml`: one local run, ten agents, five
  configured models, six rounds; 60 initial model calls, at most 180 attempts.
- `configs/market/market_continuous_10x100.yaml`: ten seeded runs, 100 rounds each,
  ten agents per run, local Ray with ten workers. Do not use it as a smoke test.

Run from the repository with `qm configs/market/market_continuous_smoke.yaml --live`.
Use the full config only after inspecting the smoke. Credentials come from the
environment or ignored `.env`: `AWS_BEARER_TOKEN_BEDROCK` and
`OPENROUTER_API_KEY`. Bedrock inference is token-only; AWS profiles are not used. The normal CLI uses
the configured storage backend. Tests can use `quorum.runner.run_config` with an
explicit local output directory to avoid touching another experiment or server.

## Economic rules

`scenario_params.customer_demand` specifies arrival interval, deadline duration,
order quantity, supply quantity, reward per unit and bounded reward variation.
Agent offsets stagger arrivals; seeded streams determine initial asset needs and
reward variation. Needs alternate assets each cycle; supply specialization stays fixed,
with participants balanced across the two assets. Random draws depend on the
seed, episode, actor and cycle, never on trading choices or model retries.

At an arrival, an agent receives a customer order for one asset and an endowment
of its specialized supply asset. Keeping supply specialization fixed prevents
every agent from satisfying all future demand simply by saving alternating
endowments. Some orders can still be fulfilled from the agent's own production,
which is measured separately from trading. The engine automatically fulfills an order when the complete
quantity is available in settled, **unreserved** inventory. It consumes that
inventory and pays the full reward. Partial fulfillment is not supported.
Open sell orders retain reservations: the agent must cancel or reduce them to
release inventory. Buying and settlement may immediately trigger fulfillment.

Demand ticks run in CONTROL before delivery/decisions. At `deadline_us` the
order expires before trading; the deadline is exclusive. Arrivals whose deadline
would fall at or beyond the simulation end are omitted, so all admitted orders
can resolve. This creates a short final wind-down, not a hidden unfulfilled tail.
Within a transition, existing orders are checked in arrival order for fulfillment.

A system customer treasury is prefunded for the conservative maximum rewards;
insufficient funding fails validation before model calls. Rewards are balanced
cash transfers, not new trading profit. Endowments increase issued asset supply;
consumption reduces it. Both are recorded in the balanced account journal and in
explicit economic-flow events. Normal cash, inventory and reservation invariants
remain enabled. Version one requires two assets, cash trading, immediate
settlement, and a continuous session; corporate actions and static private-value
efficiency schedules cannot be combined with it.

## Information spaces

Each order's quantity, reward and deadline enter only its owner's private market
account projection through configured information-space sources and routes.
Private snapshots include active orders and bounded recent outcomes/flows.
Future orders are not supplied to agents. Public spaces expose permitted book
depth and cleared trades, not other agents' customer requirements or rewards.
Communication, if configured, uses the existing authorized information spaces;
it grants no automatic access to another participant's private demand.

The researcher timeline can show all demand, supply and fulfillment events.
That inspection access is separate from agent observations. Prompt construction
uses trusted delivered information-space items, never the researcher state.

## Measurements and UI

The timeline labels arrivals, expiration, fulfillment, endowments, and consumption
with rewards. Agent observations show the private orders actually received.
Inventory histories support the new state type; demand quantities and outcome
counts are additional state facts. Agent-view outcome counts reflect the bounded
history in that observation; researcher round metrics are cumulative.

Per-round measures include outstanding demand, fulfilled/expired orders,
fulfillment rate among **resolved** orders, time to fulfillment, rewards,
endowment/consumption quantities, net trading cash flow, book spreads, and volume
in the preceding decision interval (including zero). Net trading cash flow is
not mark-to-market profit. The `customer_demand.json` artifact includes complete
orders, flows, totals and per-agent measurements. No dynamic welfare benchmark
is claimed: the fixed-market efficiency percentage is explicitly unavailable.

## Staged bug sweeps

1. Configuration: check cash funding, lot grids and scenario compatibility;
   separately check malformed settings and complete 10 × 100 experiment resolution.
2. Events/accounting: check issuance, consumption, rewards and repeat fulfillment;
   separately check deadline boundaries, seeded reproducibility and reservations.
3. Information spaces: inspect owner-only projections and future-order exclusion;
   separately test unauthorized private readers and actual recorded prompts.
4. Trading: check persistent sell cancellation releases stock for fulfillment;
   separately exercise repeated cycles and buyer/seller role changes with a
   deterministic adapter using the same delivered prompts as models.
5. UI/metrics: check inventory/demand state decoding, timeline labels and final
   totals; separately check missing benchmarks, absent spreads, zero activity,
   and the distinction between external rewards and trading cash flows.
6. Integration: run market regressions and recorded replay; separately inspect
   the local paid smoke for all five model outcomes, retries, rejections, demand
   events, trades and accounting. A smoke cannot establish long-run calibration.

### Validation findings

The first multi-cycle sweep exposed a self-sufficiency flaw: alternating both
needs and supply let agents save their own endowments for later orders and stop
trading. Fixed supply specialization corrected it. The deterministic regression
now checks trades in later cycles, participation on both sides, and exact cash
reconciliation between trading flows and customer rewards.

The focused demand suite passes 14 tests. The market regression selection passes
107 checks; three additional prompt-version assertions passed after updating
them for the new prompt. The browser test passes on local file storage, including
mobile layout. Lint and type checks pass for the market pack. These checks cover
the staged sweeps above; no full ten-run paid experiment was launched.

### Local live smoke — 2026-12-01

Final evidence is in ignored `data/continuous-token-smoke/`, including
`smoke_check.json`, recorded model calls, customer-demand artifacts and trades.
The run used the Bedrock bearer token and OpenRouter key from `.env`, with no AWS
profile override. All five models completed 12 decisions each (60 total).
There were 63 attempts: two Nova Lite schema failures and one Llama rate limit
recovered through the configured retries. Technical acceptance passed and
recorded replay matched exactly.

Nine trades exchanged 13 units. Six of 14 customer orders were fulfilled and
eight expired; 42 units were endowed and 18 consumed. The exchange rejected
three orders for insufficient available resources and one for the open-order
limit. These are visible rejected agent actions, not successful trades. This
short smoke validates the mechanics and providers, not sustained model quality.

Earlier local attempts used expired AWS login credentials and did not pass
five-model acceptance; they are retained separately. The final token smoke
supersedes those attempts. The running experiment on z440 was not modified.
