# Your first market simulation

Question: when do a buyer and seller trade, and which price do they use?

Read [the annotated configuration](../configs/market/market_first_trade.yaml) first.
It uses the existing market pack and two scripted agents. No model calls, credentials,
database server, or new trading implementation are needed. This is a mechanics
exercise with prescribed behavior, not evidence about realistic price formation.

## Predict the result

The seller starts with five ACME shares and no cash. The buyer starts with $1,000
and no shares. Prices and balances in YAML are integer cents: `10000` means $100.
Decisions are one simulated second apart; decision index 0 is time 0. Orders begin
at index 1 so the agents have received their initial market/account observations.

| Time | Action | Expected result |
|---|---|---|
| 1 second | Seller offers 5 shares at $100, GTC | Offer rests on the order book. |
| 2 seconds | Buyer bids for 3 shares at $99, IOC | No match; unfilled order expires. |
| 3 seconds | Buyer bids for 3 shares at $101, IOC | 3 shares trade at the resting offer's $100 price. |
| 4 seconds | Simulation ends | Seller's remaining 2 shares are still offered. |

GTC means good until cancelled: the order can wait on the book. IOC means immediate
or cancel: execute what can match immediately, then cancel the remainder. A buy
limit of $101 is a maximum, not an instruction to pay exactly $101.

There are no fees, borrowing, or information delays, and settlement is immediate.
The buyer finishes with $700 and 3 shares. The seller finishes with $300 and 2 shares;
those 2 shares remain reserved for its open sell order. Combined cash stays $1,000
and combined shares stay 5. Ending the simulation does not cancel GTC orders.

## Run and inspect

Use the config-only command from the repository. If `q` is not already available
in PowerShell, activate the existing environment once per terminal:

```powershell
Set-Location E:/Programming/agent_swarm/Quorum
. .venv/Scripts/Activate.ps1
q configs/market/market_first_trade.yaml
```

The run should print `"status": "completed"` and a stored run UUID. Repeating
the command creates a fresh stored run; no timestamp or output flag is needed.
`q` reads `.env` automatically and selects `data/deployment.yaml` when present,
otherwise `config.yaml`, for storage. Inspect the run and its artifacts in the
browser explorer. `engine.recording_path` is for the older directory-output
command; it does not choose the storage location for `q`.

`trades.csv` should have one trade: quantity `3`, price `10000`, time `3000000`.
`orders.csv` should contain an open sell order, an expired $99 buy order, and a
filled $101 buy order. `account_journal.jsonl` records accounting entries;
`final_state.json` contains the complete final snapshot. Start with the two CSVs.

For optional replay, use `quorum store replay --run RUN_UUID` with the UUID printed
by `q`. Replay is a separate check, not required in the ordinary run command.

## Change one thing

Copy the YAML to `configs/market/market_first_trade_exercise.yaml` and change only
the buyer's second price from `10100` to `9900`. Predict the result before running
the copy using `q configs/market/market_first_trade_exercise.yaml`: zero trades, unchanged balances, all five
seller shares still offered. Then try `10000`: three shares should trade at $100.

The automated checks cover those three prices, final balances, share reservations,
order outcomes, conservation, and recording/replay:

```powershell
pytest tests/market/test_first_trade.py -q
```

## Follow the code

Read these in order, following only this example:

1. [Configuration](../configs/market/market_first_trade.yaml): who acts and when.
2. [MarketPolicy.decide](../src/quorum/packs/market/agents.py): the `ScriptOptions`
   branch turns each scheduled instruction into a proposed order.
3. [Market scenario](../src/quorum/packs/market/scenario.py): validation and dispatch
   connect the proposed order to market state changes.
4. [Order matching](../src/quorum/packs/market/book.py): `candidates` and `match`
   determine whether orders cross and execute against resting orders.
5. [Example tests](../tests/market/test_first_trade.py): the predicted outcomes
   expressed as checks against the actual simulation.

Before expanding the example, explain why the trade was $100 rather than $101,
where the other two shares went, and why no trade occurred at 2 seconds.

## Add a final AI trade

[The AI variant](../configs/market/market_first_trade_ai.yaml) keeps the scripted
sequence and adds `ai_buyer`, starting with $200. At 4 seconds it makes one real
OpenRouter request to `openai/gpt-oss-20b`, routed to Groq. Its instruction is to
buy one ACME share at the best visible ask if affordable. The model receives the
public market observations and its own account information, then returns an order
decision. The existing market code validates and executes that decision.

`decision_indices: [4]` restricts the model policy to that turn. `quantity: 1`
caps its order size. The run permits one request, no retries, an 8,192 input-token
reservation and up to 2,048 output tokens, with a 60-second timeout. Routing uses
the project's existing price ceilings. This is a paid API call; replay uses the
recorded response and makes no new API call.

With `OPENROUTER_API_KEY` in `Quorum/.env`, run from the same activated terminal:

```powershell
q configs/market/market_first_trade_ai.yaml
```

The verified live run produced a second trade: `ai_buyer` bought 1 share at
`10000` cents at time `4000000`. Final balances were buyer $700/3 shares,
AI buyer $100/1 share, seller $400/1 share. Combined cash is now $1,200 because
the additional trader brought $200; total share supply remains 5.

The actual request, response, status, and usage are in `model_calls.jsonl`.
A model can return hold, invalid output, or a provider error, so a second trade
is not guaranteed on every live run. A completed simulation alone does not prove
the AI call succeeded: inspect the call record and trades. The automated tests
use fake responses to check both buy and hold, one-call timing, and exact replay.

## How the config defines behavior

| Section | What you choose |
|---|---|
| `scenario: market` | The installed market rules and available policies. |
| `run_id`, `episode_id` | Run label and episode identity; storage separately assigns a unique run UUID. |
| `engine` | Seed, simulated duration, decision frequency, and total model-call/token budget. |
| `actors` | Participants, their policies, and policy-specific parameters. |
| `scenario_params.instruments` | Available assets, initial reference prices, and total issued shares. |
| `scenario_params.accounts` | Initial cash and holdings. Actor IDs must match account IDs. |
| `calendar`, `broker`, `clearing`, `data` inside `scenario_params` | Trading schedule, order constraints, settlement/fees, and information delays. |
| `scenario_params.models` | Provider/model, live-call opt-in, per-request token limits, and credential variable name. |

With start time zero and `decision_interval_us: 1000000`, decision index 4 is
4 seconds. `end_time_us: 5000000` ends before 5 seconds; schedule the final action
strictly before the end. A seed controls simulator randomness, but does not make
fresh live model responses reproducible; replay uses their recorded responses.

To make a new behavior, copy the closest working YAML, change its `run_id`, and
write the desired timeline in plain language before editing:

1. Set initial accounts and instruments. Initial holdings must sum to issued shares.
2. Use `policy: scripted` for exact orders at specified decision indices.
3. Use `policy: model` for an AI decision. Set `decision_indices`, allowed `symbols`,
   maximum order `quantity`, and an `instruction` describing its task. Instructions
   guide the model; they do not guarantee its choice. Execution still enforces rules.
4. Set duration long enough for the final action and any configured delays.
5. Budget for the scheduled AI calls. The budget is shared by all model actors;
   changing one actor's schedule does not automatically raise the budget.
6. Run `q YOUR_CONFIG.yaml`, inspect trades and model outcomes, and compare against
   your prediction before changing another factor.

The original example is one run, not a statistical experiment. The generic
`workflow: experiment` envelope selects a base config and seeds, but comparison
arms come from the pack's `arms()` implementation; it does not currently accept
arbitrary treatment definitions in YAML. For a first comparison, copy the run
config, change one factor, and run each file with `q`. That produces separate
runs, not an automatically paired report.

YAML selects implemented behavior. Existing policies include scripted, model,
market_maker, noise, fundamental, momentum, parent, recall, and idle. Inventing a
new policy name or a new field will fail validation. New deterministic behavior
that cannot be expressed by these policies requires a policy implementation;
an AI instruction can describe a new objective but cannot add new market mechanics.

## Randomized quotes and allocative efficiency

For seeded scripted quotes within an absolute default ±5 price-minor-unit range,
private reservation values, information-space feeds, and auditable gains-from-trade
metrics, see [the staged implementation and formula](market-allocative-efficiency.md)
and [the ten-agent, 100-round configuration](../configs/market/market_allocative_efficiency.yaml).
