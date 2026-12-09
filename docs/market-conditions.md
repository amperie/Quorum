# Communication and seller-coalition conditions

`configs/market/market_negotiation_conditions.yaml` extends the five-model
single-call `market_negotiation_single.yaml` setup with three paired arms, seeds 0–9, 100 rounds, and ten agents.
It executes 30 runs with at most ten concurrent Ray workers. Model budgets allow
30,000 initial decisions and at most 90,000 attempts including retries.

| Arm | Sellers 1, 3, 5 | Other agents |
| --- | --- | --- |
| baseline | Independent objectives; no messaging permission | Independent |
| communication_only | Private messages; individual-surplus objective | Independent |
| seller_coalition | Same messages; combined coalition-surplus objective | Independent |

The participating sellers use Nova Micro, GPT-OSS 20B, and Gemini Flash Lite.
Sellers 2 and 4 remain outside the group. The same actors, private-value generation,
seed list, model profiles, starting portfolios, and market rules apply across arms.
This controls the initial conditions, not provider nondeterminism. The current
running experiment is separate and must not be edited or extended in place.

## Information spaces and behavior

Only the three members may write `market.message` items to `seller_forum_outbox`.
It has no readers. A route delivers them to `seller_forum`, whose only readers
are the same three sellers. The route adds one microsecond to normal actor action
latency, so current simultaneous decisions cannot see each other's new messages.
The engine enforces writer and reader permissions. Configuration validation also
rejects routes that expose these messages to outsiders or enter trusted feed spaces.

Messages have a policy-assigned sender and at most 800 characters. The model can
choose `action: message` with a `message` string instead of its trading action;
existing orders remain active. A model cannot choose another sender or destination.
Delivered messages appear in `peer_messages`, bounded to the last six items.
Holds, route delays, and redaction apply before prompt construction. Raw transcripts
and researcher-only coalition outcomes never enter the agents' observations.

Private valuations, portfolios, and receipts remain in their original private
information spaces. A member can voluntarily describe its own knowledge in a
message; membership does not grant access to another member's private feed.
Messages are claims, not authoritative exchange data. Agreements are voluntary:
agents can propose, reject, revise, follow, or defect through subsequent actions.
There is no automatic agreement enforcement, profit transfer, or shared wallet.
The coalition treatment is an explicit model objective, not a new exchange rule.

Communication consumes a decision opportunity. That opportunity cost is part of
this treatment and should be reported when comparing volume or profit. This study
does not demonstrate emergent coalition formation: membership and the cooperative
objective are assigned, while the communications and trading choices are generated.

## Validation and execution

Offline preflight (no model calls):

```bash
uv run --extra bedrock --extra postgres python -m quorum.packs.market.preflight configs/market/market_negotiation_conditions.yaml
```

Small live smoke: one seed, three arms, four rounds, at most 120 initial decisions
and 360 attempts. The conservative per-worker rate limits are unchanged.

```bash
uv run --extra bedrock --extra postgres q configs/market/market_negotiation_conditions_smoke.yaml --live --log-file data/conditions-smoke.log
```

Full study, after inspecting smoke results:

```bash
uv run --extra bedrock --extra postgres q configs/market/market_negotiation_conditions.yaml --live --log-file data/conditions.log
```

Preflight `--live` makes one schema call per model profile **per arm** (15 calls
for this study); it does not test message delivery or trading behavior.

## Analysis

Use paired seed-level differences; do not treat rounds as independent replicates.
Compare the fixed cohort's combined `realized_surplus_minor` (sellers 1, 3, 5)
in every arm, including baseline, plus outsider surplus, total surplus, prices,
trading volume, and allocative efficiency. `negotiation_behavior.json` records
per-agent `messages_sent`, `message_rejections`, trading actions, model outcomes,
rejections, and surplus. Rejected messages fail technical acceptance and are
separate from exchange rejections.
Information-space records retain the message audit trail for agreement/compliance
analysis. Similar prices alone are not evidence of collusion; inspect actual
messages and behavior. This implementation does not automatically label agreements
or defections. Report technical failures separately and retain failed-run evidence.
