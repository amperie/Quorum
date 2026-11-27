# Engine integration plan and evidence

The engine is generic and single-threaded. Application startup selects storage; recording, model persistence, replay, and results services depend only on its public API. Scenario/policy code receives no backend. Scientific configuration excludes storage and secrets. Existing `core/` and `services/` packages are retained; `python -m quorum` is the application entry point, replacing the historical proposed `swarmlab` name.

Each phase requires two bug sweeps, regression tests, repairs, and a commit before the next phase:

1. **Contracts and startup (F0–F2):** strict YAML engine configuration, validated scenario protocols, canonical encoding, deterministic scheduler/random streams, offline CLI.
2. **Durable transitions (F3):** isolated candidate state and queue, canonical transition records, initialization, recording receipts, stable retry identities, failure rollback.
3. **Agents and delivery (F4):** frozen views, authenticated proposals, stable tie ordering, delayed public/private delivery, holds and duplicate-action rejection.
4. **Recorded model gateway (F5):** provider-neutral fake/recorded modes, request identity, budgets, recorded artifacts/results before consumption, failure outcomes.
5. **Lifecycle and exact replay (F6):** manifests, final artifacts/metrics, backend-neutral orchestration/CLI, replay from reset using the same engine, compatibility checks and no provider calls.
6. **Experiments and acceptance (F7–F8):** projected observers, fresh paired arms, expected-run manifest, toy scenario integration, complete engine/backend tests on both stores.

After all phases, perform two additional system sweeps and run the complete suite with disposable PostgreSQL/MinIO, including migration regressions. Checkpoint restoration, execution leases/fencing and automatic crash resume remain deferred; interrupted runs retain their last durable boundary and are reported as incomplete by orchestration/replay. No live model provider is necessary for acceptance.

## Evidence

Implementation evidence is appended after each phase's gate passes.

### Phase 1

Implemented strict contracts, canonical serialization, scheduler, counter-based versioned randomness, toy YAML, and offline validation CLI. Sweep 1 checked numeric/config validation and scheduling boundaries. Sweep 2 checked snapshot isolation, duplicate restored identities, deterministic ties, and independent random streams; restored queue identities now fail closed. Four contract tests passed, including 100 equal-time events and subprocess CLI validation. The existing module-based repository layout is retained.

### Phase 2

Implemented isolated state/queue candidates, initialization commits, canonical engine records, storage translation, and explicit retry of an already-prepared transition. Sweep 1 injected handler, invariant, scheduler, and lost-acknowledgement failures; committed state and queue remain unchanged until acknowledgement, and retry does not reexecute domain code. Sweep 2 checked mutable handler inputs, half-open horizons, same-time cycles, and non-success receipts; fixed publication on a pending receipt and copied plugin inputs. The phase gate passed 29 engine/recording/storage/adapter tests.
