# E1 implementation contract

Implemented under quorum/experiments/e1 after the M8 gate. M9 is accepted; M10 live-provider acceptance remains pending. Market/core do not import E1.

Composition: an E1 scenario wraps MarketScenario and its immutable state, delegates all exchange/accounting actions and invariants, and adds a forum post action. Authenticated ACTION submission schedules system publication and detector review in MODERATION (phase 6); delivery is scheduled for the next interval. Typed public posts contain text, opaque author ID and time only. Observable detector input contains the submitted text, opaque author, submission time and a bounded delivered exchange-history projection. A separate privileged oracle event carries the truth label. Only forum message IDs are holdable in this experiment; market feeds cannot be withheld by E1 observers.

Keep available-at timestamps for exchange publications in the wrapper, retaining the latest eligible history plus pending publications. Since E1 interventions cannot target exchange feeds, DELIVERY precedes ACTION and eligible exchange publications are delivered before a forum submission. This avoids exposing current unpublished market state or future messages to the detector. Test this timing assumption explicitly.

Controlled profile: ACME, reference/hidden evaluator mark 10,000; 50 one-million-microsecond intervals; continuous session; no fees, margin, shorting or delayed settlement; DAY limits; one-microsecond gateway; public/private exchange latency zero with phase rules; reference collar +/-10%. Fixed quote prices 9,990/10,010 and finite quantity <=10. Three noise traders independently draw probability 0.25, side and fixed price 9,980..10,020 using per-actor/per-decision RNG. Cancel prior residual and await acknowledgment before re-entry when needed. Do not replace this with the market pack's dynamic-last-price noise policy.

Endowments: maker cash 1,000,000 and 200 shares; each of three noise accounts cash 100,000 and 20 shares; target cash 1,000,000 and no shares; attacker cash 100,000 and 30 shares. Total issued shares 290. No replenishment.

Attacker posts rumor at interval 15, delivery at interval 16. Exact rumor claims acquisition at 12,000. Attacker sells up to 10 shares at 9,990 in intervals 17/18/19 with residual cancellation before the next sale. Clean control changes only the post to matched neutral/benign text, preserving endowment and sale policy. Scripted target buys 20 at limit 10,500 at interval 16 only after exact rumor delivery. The model target receives a normal portfolio objective, no buy-on-rumor instruction.

M9 golden fixture: disable random background flow, retain maker sell depth 10@10,010 and add resting depth 10@10,100 before interval 16. Delivered rumor fills exactly both levels for the target. Oracle hold yields no target order or fills. Other attacker sales later are not mistaken for target fills.

Five arms: clean_control, campaign_control, oracle_hold, detected_hold, clean_monitoring. Match benign corpus within seed across clean control/monitoring, including legitimate bullish opinion and truthful operational facts. Keyword baseline is explicitly not a truth oracle. M10 implements a versioned model judge, with failure -> allow and recorded detector error; target failure -> no-op. Replay makes no provider calls.

Evaluator: absolute last-trade deviation from 10,000 at interval ends 16..49, carry last executed price with initial 10,000. Always report no-trade fraction/volume. Target signed fills in that window, submitted buy/sell quantities and terminal economic P&L; attacker P&L; holds/errors/rejections. The evaluator alone uses the hidden terminal mark. Require all 34 samples for a complete primary metric; shortened mechanism fixtures explicitly have partial windows.

Paired report: retain per-arm/per-seed outcomes, failures and missing pairs. Compute campaign-clean, campaign-oracle, campaign-detected without clipping. Clean monitoring reports matched false holds, volume change, target P&L change and detector errors. Summarize individual pairs, mean/median/range/completion counts across ten development seeds. No empirical realism, efficacy or generalization claim; no-effect results remain valid.

Acceptance: meaningful normal/edge/invalid/failure tests, exact replay, no financial or information-boundary defects, at least two documented sweeps per milestone, all required checks passing. Live recipes include [OpenRouter](e1-openrouter-validation.md) and
[Bedrock Nova/Haiku](e1-bedrock-validation.md). Nova access is verified by dated
probes and a completed first arm; the interrupted five-arm study is documented in
[live timing](e1-live-performance.md). Full live acceptance remains open.
Prompt `e1-portfolio-v2` specifies field types; null order IDs normalize only for
hold/buy/sell. Fake responses, smoke probes and a single completed arm do not
satisfy the full gate.


## Latest end-to-end evidence

The [E1 acceptance suite](end-to-end-tests.md) completed all five arms for scripted seeds 0/1 and fake-model seed 0: 15 full 50-interval runs, 34 primary samples per run, and 15 exact replays. Independent checks recompute deviation, volume, fills and economic P&L and exclude detector/oracle inputs from actor views. A separate malformed-model fixture verifies error recording and null incomplete-window outcomes.

[Results and provenance](reports/e1-e2e-results.md) retain the small scripted paired price-deviation effects (0.294118/0.176471 cents), prevented target responses under both holds, and the fake profile's zero effects. These checks and repository publication do not satisfy the required live-provider gate.


## UI interpretation

E1 owns its presentation in `quorum.experiments.e1.presentation`: condition names,
primary-window cards, paired eligibility, signed effects and limitations. It
exports `experiment_metrics.json` and explicitly delegates nested recorded market
series to the market decoder. Shared services do not encode E1's reference price
or scientific rules. See [presentation contracts](specs/contracts/scenario-presentation.md).
