# Framework and scenario API

For AI implementation agents, [creating-a-pack.md](creating-a-pack.md) is the
complete required/optional interface and recording specification.
[scenario-presentation.md](scenario-presentation.md) defines metadata, outcome
payloads, scientific comparisons and chart decoding. Shared UI code owns no
scenario-specific scientific interpretation.

The dependency direction is CLI/runner -> core protocols, with packs and experiments importing core. Core imports no market or E1 code. E1 wraps the market; the market imports no E1 code.

ScenarioProtocol defines initialize, initial_schedule, view_for, validate, transition, assert_invariants, metrics and serialize_state. initialize returns a registered immutable Record; initial_schedule returns ScheduledRequest records. transition returns TransitionResult(next_state, events, scheduled_requests). The engine owns IDs/time/actor authentication, validates consequences, journals the candidate and publishes it atomically. Domain failures can commit an explicit diagnostic and stop via failure_reason.

Use packs/toy_transfer as the smallest complete example, and packs/market/scenario.py for a financial pack. Register each scenario/action/event schema explicitly. Implement `ScenarioPlugin`, register its class as a `quorum.scenarios` entry point in the pack distribution, and add a validated config profile, meaningful tests and replay fixtures. No runner/CLI edit is needed. Follow the [complete pack-authoring guide](creating-a-pack.md), including custom `SchedulerProtocol` implementations and optional-component defaults. A new economic mechanism requires code and tests; YAML cannot execute arbitrary handlers.

AgentPolicy.decide(view, context) returns list[Proposal]. Views contain only permitted delivered data, and are frozen before all policies run. context exposes time_us, decision_index, actor-scoped rng and an optional bound model gateway. Policy memory must be explicit recorded state; do not hide mutable strategy memory in globals/closures. Local Python is trusted extension code, not a security sandbox.

A market proposal uses the existing common action types:

```python
from quorum.core.contracts import Proposal
from quorum.packs.market.types import Submit

order = Proposal(
    kind="market.submit",
    client_action_id="my-intent-17",
    payload=Submit(symbol="ACME", side="buy", price=10000, quantity=1,
                   time_in_force="DAY"),
)
```

Client IDs identify intent and are deduplicated per actor. The engine supplies actor/time/sequence; proposals cannot override them. Feasibility is rechecked on arrival. Cancel and Replace reference an owned order ID; replacement quantity means desired unfilled residual. Reenter performs a committed cancellation, acknowledgment delay and separately risk-checked new arrival.

PublicSnapshot and PrivateSnapshot are the market policy observation contracts; use observations(view) from market/agents.py. Public depth/trades have no private participant identity. Account snapshots include owned orders, settled/pending balances and own loan contracts. Private value signals are explicitly routed to configured fundamental policies. Do not inspect scenario state or the future queue from a policy.

Model adapters build versioned prompts from permitted views and use ModelGateway.complete. Invalid responses/failures are typed recorded results; policies choose the documented fallback. E1 uses a normal portfolio objective with semantic action validation; its optional judge sees DetectorInput only and defaults to allow on error. The oracle alone receives privileged labels.

Observers receive named allowlist projections and may return typed holds only for exposed message IDs. They cannot mutate account state or retroactively undo delivery. Intervention/model activity uses independent RNG scopes, so unrelated calls do not shift scripted random streams.

Optional [information spaces](information-spaces.md) use the same delivery and
transaction contracts. Set `engine.information_spaces`; register payloads and emit
`SpaceWrite` through the authenticated `space.write` action or trusted
`core.space_write` domain event. Actors receive `SpaceItem` wrappers in their
existing views; member observers receive the same delayed/redacted content.
Legacy views and publications continue independently. No existing pack is silently
migrated, and observer membership alone does not grant hold authority.

Before adding a pack or policy, demonstrate: normal and boundary behavior; invalid input/failure handling; invariant preservation; visibility/timing boundaries; exact reset replay without external calls; and at least two documented bug sweeps. See progress.md for the accepted evidence format.
