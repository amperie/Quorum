# Multi-model negotiation implementation

Scope: five models, ten actors, resting-order negotiation, explicit surplus objectives,
delivered feedback, behavioral evidence, and two runnable configurations. Full experiment:
10 seeds × 100 decision rounds × 10 actors = at most 10,000 initial calls.
The current parallel configuration uses ten local Ray workers; additional behavioral treatments remain deferred.

## Stage 1 — model routing

Implemented actor-bound named profiles with shared gateway accounting and replay;
optional OpenRouter reasoning for non-reasoning models. Legacy shared settings retained.

- Sweep 1 (routing/configuration): unknown profiles rejected; same model IDs can use
  different actor-bound hosts; added mixed-profile concurrent execution/replay tests.
- Sweep 2 (authorization/compatibility): closed a wrapper live-opt-in bypass; corrected
  test imports. Four new tests and 70 existing model/policy/replay tests passed.

## Stage 2 — order lifecycle

Opt-in versioned NegotiationDecision supports GTC/IOC. Legacy MarketDecision stays
unchanged. Cancel/replace use existing broker rules; policy-invalid commands produce
rejection receipts rather than silently looking like holds.

- Sweep 1 (order accounting): verified existing reservation, partial-fill, cancellation,
  and residual replacement behavior. No matching-engine rewrite needed.
- Sweep 2 (recording/replay): exercised model quotes at 80/100 revised to execution at
  90 and exact replay; invalid cancel recorded separately. 42 focused tests passed.

## Stage 3 — objectives and feedback

Added a compact delivered-only prompt with surplus objective, negotiation instructions,
own orders, available resources, remaining marginal values, receipts, and horizon.
Oversized context becomes an explicit rejection; no silent truncation of active orders.

- Sweep 1 (information boundaries): tested owner filtering, consumed marginal values,
  delivered rejection feedback, and remaining horizon. No researcher state in prompts.
- Sweep 2 (budget/replay): tested no-call context rejection; retained legacy prompt and
  schema. Initial combined check had 16 passes and temporary-directory setup failures;
  rerunning affected tests with a workspace-local temporary directory.

Affected replay tests subsequently passed (21); targeted mypy passed.

## Stage 4 — configurations

Created the four-round smoke and 100-run/100-round experiment, both with ten agents
and five models. Full experiment uses the smoke as its base, one arm, serial seeds
0–99, no retries, and sufficient call/token reservation budgets.

- Sweep 1 (economics/dimensions): validated supply, funding, ordered values, five
  distinct model IDs, ten actors, 10 seeds and 100 rounds. No capacity resets.
- Sweep 2 (execution/replay): offline ten-agent negotiation executed trades and
  replayed exactly; all 10 new tests passed in 68.53s. This is integration evidence,
  not a promise of live-model trading behavior or throughput.

## Stage 5 — behavioral evidence

Added final behavioral JSON, participant round metrics, and order identity/TIF in
existing pack-driven explorer details; no separate frontend subsystem.

- Sweep 1 (metric definitions): checked denominators, missing values, final attempts
  versus retries, holds versus failures, original-order waiting times and maker/taker
  identities. Added known-sequence assertions.
- Sweep 2 (execution edge cases): found that immediately filled replacements replace
  the outcome reason; now revisions use accepted command kind. Corrected a YAML
  indentation error introduced while adding pacing. Nine focused tests passed.

## Stage 6 — preflight and hardening

Added offline dimension/budget inspection, bounded live schema checks and process-wide
model pacing. Extended recording/replay tests to the new artifacts and fenced outputs.

- Sweep 1 (provider integration): live probes exposed missing explicit `qc` selection
  and Gemini's routing slug; corrected both. Nova Lite returned fenced JSON; added
  opt-in strict wrapper handling with raw evidence retained.
- Sweep 2 (deadlines/compatibility): checked shared pacing, deadline rejection before
  dispatch, wrapper live authorization and legacy parser behavior. Twelve focused
  tests passed; strict mypy passed before the final regression pass.

## Final sweep and validation

- Regression scope: 162 tests passed in 56.62s, excluding the already-run slower
  ten-agent offline test. Ruff passed and strict mypy checked 134 source files.
- Final evidence review added scheduled-decision coverage to technical acceptance
  and recovered quote context for replacements whose symbol field is unused.
- Live schema checks passed for all five models after profile/routing/fence fixes.
  Individual small schema requests took about 0.54–2.12 seconds in that check;
  these are not sustained throughput measurements.
- First live smoke (`runs/negotiation-live-smoke-6c7fde04`) retained a schema failure
  for an empty unused TIF on hold and an execution-collar halt. Corrected the schema
  for unused TIF only; new buy/sell orders still require GTC/IOC. Widened the scenario
  collar to 30% to contain its private values plus seeded randomization. Replay passed.
- Second smoke (`runs/negotiation-live-smoke-7b908be8`) passed 40/40 model responses
  and replay, traded 25 shares, but the Llama seller submitted four wrong-side orders.
  Added explicit per-asset buyer/seller roles rather than silently correcting actions.
- Third smoke (`runs/negotiation-live-smoke-f85e7598`) had 40/40 valid responses and
  exact replay, with 30 shares traded and all ten agents participating. Its strict
  acceptance failed on one Nova Micro quantity-100 proposal against a quantity-5 cap;
  the policy correctly rejected it. Added the numeric action cap directly to prose,
  retaining the same limit and strict acceptance criteria.
- OpenRouter account credits were checked separately from the key spending limit:
  approximately $9.95 remained at the check. The $50 key limit is not account credit.
- Final presentation review updated the OwnOrder test fixture to include its real
  schema's order ID and TIF, and tests assert both are rendered. Preflight rejects
  no-model configurations and avoids shared/named-profile alias collisions.

Final follow-up checks: 75 presentation/round-metric/configuration-CLI/negotiation/
pacing tests passed in 69.77s (the previously exercised ten-agent offline test was
deselected). Ruff passed; strict mypy passed for all 134 source files.

Final live smoke: `runs/negotiation-live-smoke-a0cb26a3` completed in 87.12s with
40/40 successful model responses, complete decision coverage, no policy rejections,
42 shares traded, and all ten agents participating. Three exchange rejections were
`too_many_orders`; these are preserved behavioral outcomes, not silently repaired.
Realized gains were 138,695 minor units and allocative efficiency was 13.4378% after
four rounds. These are smoke observations, not model rankings or a full-run forecast.
Strict technical acceptance passed. Offline replay matched exactly in 26.45s.
The recording includes `live_validation.json` and `negotiation_behavior.json`.

The 100-run paid experiment has not been launched; dimensions and budgets are
validated offline, but full-horizon performance and economic outcomes remain
unmeasured. Parallel seeds and additional behavior treatments remain deferred.
No browser acceptance suite was run: presentation changes were covered by the
existing presentation/round-metric service tests and recorded artifact checks.


## Ten-run parallel configuration revision

Replaced the original 100-run config with `market_negotiation_10x100.yaml`:
seeds 0–9, 100 rounds, ten agents, ten local Ray workers, at most 10,000 calls.
Divided per-worker model pacing by ten and set a two-hour task timeout. The
smoke config is unchanged. This supersedes the earlier deferral of parallel seeds.

Sweep 1: offline preflight and resolved-config checks verified dimensions, budgets,
merged profile settings, and combined configured request rates. Five focused
configuration/scheduler tests passed.

Sweep 2: reviewed worker serialization, credentials, transfer/expanded size limits,
timeout cancellation, and recovery behavior. Five worker transport tests passed,
including size rejection, import recovery, and replay. The resolved config passed
a cloudpickle round-trip at 14,093 bytes. Remaining operational risks are recorded
in `market-negotiation.md`; full-horizon live result size is still unmeasured.

Final sweep: a real local Ray toy experiment matched serial results and replay
(1 test passed in 32.65s). Diff whitespace and focused lint checks passed.
The paid ten-run experiment has not been launched.
