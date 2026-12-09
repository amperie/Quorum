# Market participants and feeds

## Framework-managed model agents

The market pack owns trading prompts, compact authorized observations, decision
schemas, and order conversion. The framework owns provider invocation, system
instructions, space descriptions/claims, typed communication tools, budgets,
explicit completion, and replay. Set `params.runtime: loop` for intermediate tool
calls and repeated model reasoning; `single` remains the default.

`communication_space_ids` selects allowed destinations (or use the legacy single
`communication_space_id`, not both). Single-call message decisions use the
framework's `send_message` tool. Looping agents can stage messages and then choose
a final trade or hold; nothing is released until the turn finishes. Technical
acceptance distinguishes model calls from decisions and rejects failed turns.
For pack-defined custom agents and all configuration fields, see [the runtime API](agent-runtime.md).

Actors are configured under `actors`; policy parameters are strictly validated before a run creates artifacts. Asset IDs remain stable after ticker changes. Policy `symbols` select asset IDs; submitted orders route to the currently delivered ticker.

Policies: `idle`; `market_maker` (quantity, spread_ticks, inventory_target, skew_ticks); `noise` (quantity, probability_bps, range_ticks); `fundamental` (quantity, noise_ticks, threshold_ticks); `momentum` (quantity, lookback, threshold_bps); `parent` (one symbol, quantity per slice, total_quantity, side, deadline_index, limit_price); `scripted` (orders with decision_index, symbol, side, quantity, price, time_in_force); `recall` (decision_index); `model` (symbols, maximum quantity, model_profile, instruction, runtime, runtime_limits, negotiation and communication options). Trading policies accept an optional symbols list; empty means all assets, except parent execution requires exactly one.

Quantities in adaptive policies round down to asset lots. Parent total and limit price adjust for integer splits; its quantity parameter remains a per-decision current-share slice. Momentum normalizes integer splits, not dividend total returns. Fundamental agents receive individually seeded noisy values, never the future shock schedule. Noise uses actor/decision-scoped RNG. Scripted order times refer to decision indices, and require delivered public/private observations at that decision; an instruction at index zero with positive initial feed latency will not execute.

Public snapshots include aggregated depth, anonymous trades, sampled prices and released public announcements. Private snapshots include only the actor's account, orders, cumulative own volumes and loan contracts to which it is a counterparty. Framework receipts acknowledge accepted/rejected commands privately. Neither public snapshots nor model prompts include experiment role labels or future environment schedules.

`scenario_params.data` controls public_latency_us, private_latency_us, depth_levels and history_limit. The default actor order latency is broker.gateway_latency_us; actor.latency_us overrides it. Feed publications after the DELIVERY phase arrive no earlier than the next microsecond even when configured latency is zero. Actor views contain the newest *delivered publication* per snapshot stream. Old delayed publications cannot overwrite newer ones; all publications remain in the audit trail.

A noise cancel/re-entry request commits its cancellation first. The new order arrives after private acknowledgment latency plus that actor's gateway latency (each bounded below by one microsecond for this workflow). The new order passes ordinary broker checks again; cancellation does not reserve buying power for re-entry. Replacements use the common atomic broker action. Stale account revisions reuse client IDs so repeated decisions cannot stack identical quotes while acknowledgments are pending.

Market makers have finite configured cash and inventory; no policy resets or replenishes either. Their preliminary sizing is bounded by settled resources, and the broker remains authoritative for fees, shared cash across assets, reservations and margin. Risk rejections are recorded, not converted to synthetic fills.

Models use the same typed submit/cancel/replace actions. Fake is the default. Live calls require explicit live=true, provider, model and a nonzero engine model budget. HTTP/OpenRouter use HTTPS and credential environment-variable names; Bedrock uses the selected model and region with `AWS_BEARER_TOKEN_BEDROCK`; it does not fall back to AWS profiles, SSO, or IAM-role credentials. Credentials are read by the adapter and never written into artifacts. Invalid output/provider failure/timeout/budget exhaustion produces no order and a recorded model outcome. Replay consumes recorded outputs and never calls the provider.

## Diagnostics

Every market run writes diagnostics.json and diagnostics.md. The JSON includes sampled spread/depth, split-adjusted returns, turnover, absolute-return lag correlation, book imbalance, cancellation rate, inventories, signed trade-to-trade price movement, recovery after detected >50% depth drops, no-trade fraction and default frequency. Null denotes insufficient/undefined observations, not zero. These are synthetic diagnostics without calibration or empirical validation.

`uv run --locked python -m quorum sensitivity --config configs/market/market_sensitivity.yaml --output runs/sensitivity` creates baseline and five paired one-factor probes. It refuses overwrite, retains failed runs and unchanged outcomes, and writes definitions and limitations with each report. Use additional seeds and an explicit calibration/holdout protocol before making behavioral or real-market claims.


The margin profile includes a deliberate stress: after settlement, the counterparty posts an outlying sell quote at 25,000. Conservative ask marking drives the short borrower into default; the protected buy-in cannot manufacture liquidity beyond its collar. This demonstrates accounting and failure handling, not a realistic price process or calibrated default rate.


The market plugin declares outcome labels and price/volume chart series in its
presentation hooks. Samples remain recorded observations, not reconstructed prices
or calibrated effects. Diagnostics exports are downloadable technical evidence;
they are not all automatically promoted to headline cards. See
[scenario-presentation.md](specs/contracts/scenario-presentation.md) to extend these declarations.

## Space-routed feeds and private-value efficiency

The optional `information_space_feeds` binding replaces legacy market feeds with explicit world-source and recipient-space routes. This is required for the new `private_values` efficiency mode. Scripted quotes can independently enable `price_randomization` with an absolute `range_minor` (default 5). See [configuration, formulas, privacy and supported assumptions](market-allocative-efficiency.md).
