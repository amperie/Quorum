# Clean-room worker queue pack

## Design and oracle (written before implementation)

A single scripted worker processes a finite queue. All jobs are identical, indivisible,
and ready at the start. No arrivals, contention, retries, messages, model calls or
real-world inference. Time is simulated microseconds (µs); jobs are integer counts.
One decision every 10 µs from 0, horizon 19 µs, action latency 1 µs.
At a tick the actor sees its privately authorized queue length and capacity and
proposes min(queue, capacity) jobs, or no action if empty. A system schedule is
unnecessary. Only the authenticated worker can process a positive integer number
of available jobs within capacity. State invariant: completed + waiting = initial.

Before code, calculate five initial jobs:
- One-job capacity, any seed: t=0 sees 5; t=1 completes 1; t=10 sees 4; t=11
  completes 1. Final completed=2, waiting=3, executed batches=2.
- Three-job capacity: t=0 sees 5; t=1 completes 3; t=10 sees 2; t=11 completes 2.
  Final completed=5, waiting=0, executed batches=2. Difference +3 jobs.
- Empty queue: two observations of zero, no execution; all final metrics zero.
- Neither arm is stochastic. Seeds 31,32 reproduce these same traces; not
  independent empirical evidence or a statistical estimate.

| Design field | Contract |
|---|---|
| Audience/default question | Researcher choosing worker capacity: How many queued jobs finished by the simulation end? |
| Primary source/units/scope | final recorded completed_jobs; jobs; full recorded run |
| Context | waiting_jobs and executed_batches; jobs and batches respectively |
| Meaning/limits | finished vs remaining; not wall time, arbitrary throughput, causal generalization or efficiency |
| Applicability | every valid queue config; absent/failed/incompatible measurement is unavailable, never 0 |
| Candidates | Three metric cards (answer obscured), queue trajectory (trend not essential), one prioritized semantic answer plus two contextual values (selected); no frontend changes |
| Disclosure | answer and context first; exact original metric definition/value on demand; decision visibility via timeline, with recorded pre-action observations, not final state |
| Compare | same workload/window, actor/policy/version and matched seeds; only capacity changes; inspect final metric values for the two conditions; no statistical claim |
| Acceptance | discover paired recorded experiment, find answer 5 jobs and remaining zero, open exact evidence; inspect worker's t=10 observation of 2 jobs; compare to 2 completed jobs in one-job arm; reload/switch; narrow mobile; reject bad declaration and unknown plugin without invented result |
| Missing/error | no false success if ingestion incomplete; no fallback invented domain question; generic evidence still usable |
| Action/accessibility | read-only, keyboard disclosure, accessible text/table rather than a plot as primary |

Visibility matrix: researcher records the authoritative queue state and execution
events; only actor `worker` gets a private legacy direct decision view (waiting,
capacity), with no public data and no feedback route or information-space wires.
It learns updated waiting on the next frozen view. No observations are delivered to
unspecified actors; unknown reader is rejected. No actor-written messages, observer,
hold or intervention capabilities. Recorded round metrics refer to the actor's
actual private view, pre-action. Researcher exports never become policy inputs.

Installation and acceptance: see the standalone recipe in
`docs/specs/contracts/research-presentation-v2.md`. This fixture is independent of
the first clean-room pack and uses the published counter starter and public SDK.
