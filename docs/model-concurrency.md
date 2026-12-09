# Bounded model-call concurrency

Set the limit in the existing experiment config:

```yaml
engine:
  model_budget:
    max_concurrency: 4
    max_calls: 100
    max_tokens: 1000000
    timeout_seconds: 60
    max_retries: 1
```

The default is **1**, preserving serial behavior. Values from 1 through 32 are
accepted. The limit applies to one run's model gateway, not all processes or an
entire provider account. It does not override call/token budgets, retry limits,
provider rate limits, or live-call opt-in.

## Execution and determinism

All agents receive the existing frozen decision-boundary views and independent
seeded random streams. In the seeded actor order, the framework forms bounded
batches of independent policy instances. Synchronous policies need no API
change: they still call `context.models.complete(request)`. Framework runtime
agents await `turn.call_llm(...)`; `RuntimePolicy` bridges their async reasoning to
the same coordinator. Agent workers submit requests and await recorded responses.
Within one turn, calls must be sequentially awaited. A loop may make multiple
logical calls before `finish()`; `max_concurrency` is not a per-turn loop limit.

At each request barrier the coordinator reserves the maximum input/output token
allowance and a call slot in actor order, then dispatches admitted requests
concurrently. Completions are collected and durably recorded in that same order,
not network arrival order. Only after recording does the coordinator return
responses to agents. Multi-call policies resume and reach the next barrier.
Their later requests can depend on their own earlier responses.

Proposals are validated and scheduled in the original actor/proposal order.
World transitions remain serial. Faster model responses do not get earlier
simulation timestamps or priority. No pack-specific scheduling logic is used.

Packs must use independent agent policy instances and thread-safe provider
adapters when opting into concurrency. Shared policy instances automatically
fall back to the serial decision path. Policies should not use shared mutable
global state, wall-clock arrival order, or unscoped randomness. Built-in adapters
use request-local transport state. CPU-heavy or non-returning policy code is not
made cancellable by this feature.

## Budgets, failures, and replay

Reservations are held until the entire admitted wave settles. Usage refunds can
fund later waves. A request that cannot reserve its full allowance is recorded
as budget-exhausted. Under tight budgets, increasing concurrency can therefore
change which requests are admitted compared with serial execution; the setting
is part of the recorded configuration. Increasing the limit does not promise
identical live model output or lower total cost.
Provider-reported usage above a request's declared allowance is still charged
and reported as budget-exhausted; reservations cannot undo an already billed
provider overrun.

Retries run in deterministic subsequent waves, use the same admission checks,
and retain the existing retry count and backoff limits. A terminal failure with
`stop_on_error` stops later dispatch; already admitted requests finish and remain
billable and recorded. A deadline exceeded while the provider worker may still
be running blocks later requests from that actor; `stop_on_error` additionally
halts later gateway dispatch. The actor's in-flight request is not replaced with
another request. Python cannot cancel
an arbitrary network adapter thread, and a remote request may still be billed.

Recording failure charges all admitted work, releases waiting policy workers,
and fails the round without committing its actions. Calls are not silently retried
after durable recording fails.

Replay reconstructs the same waves, admission decisions, request identities,
retry sequence, accounting, and action order from recorded responses. It does
not contact providers or wait through retry backoff. The existing verification
still rejects mismatched requests, charges, missing evidence, and incompatible
configuration/code.

`timing.json` reports concurrent provider waiting as elapsed batch wall time,
rather than summing overlapping request durations. Independent runs/seeds are
still executed serially; this feature parallelizes model-dependent decisions
inside a run. Synchronized batches prioritize predictable budgets and evidence
order over maximum utilization when one agent is much slower than its peers.

## Validation phases

1. Gateway: sweep one covers reservations, refunds, duplicate requests, bounded
   overlap, and recording order. Sweep two covers retries, stop-on-error,
   in-flight timeouts, recording failure accounting, and tampered replay.
2. Agent integration: sweep one covers frozen views, deterministic action order,
   independent RNG/context, and dependent requests. Sweep two covers identity
   spoofing, invalid requests, policy exceptions, shared instances, and releasing
   blocked workers on failure.
3. Integration: sweep one records concurrent model decisions through market and
   toy packs. Sweep two verifies replay with provider calls forbidden, portable
   export/import replay, default-serial regressions, and a controlled fake-latency
   check. No live or paid provider calls are needed for these tests.

Validation on 2026-11-28: the final focused concurrency/cross-pack end-to-end gate
passed 25 tests. The broad core/recording/replay/configuration/E1 regression run
passed 359 tests, skipped two remote-backend tests, and deselected five remote
variants. Its one E1 replay failure detected a source fingerprint change during
the run; the isolated unchanged-source rerun passed. Atomic export publication
was rerun outside the Windows sandbox after hard-link permission errors. Ruff
and the core type check passed. PostgreSQL/MinIO and live providers were not used.
Concurrent UI work was left untouched.
