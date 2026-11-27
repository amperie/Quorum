# Repository consolidation and engine/storage integration

## Corrected baseline

The existing engine, market pack, and E1 experiments were implemented in `C:\Users\pablo\Documents\Programming\Quorum`, committed and pushed as `1aeae59`. Their historical acceptance record reports 455 tests and 15 exact E1 replays. The storage work used `E:\Programming\agent_swarm\Quorum`, whose remote-tracking branch was stale at `a338cbc`. The resulting claim that the engine did not exist was incorrect.

The earlier checkout was inspected: it is clean, has no untracked code, and points to `1aeae59`. Its source is merged into this working repository. No source or run evidence was deleted from the older checkout. The duplicate prototype created during this misunderstanding is preserved on `archive/engine-prototype-before-existing-engine-found` and reverted from main. The tested existing engine is the integration target.

## Consolidated layout

- `src/quorum/core`: existing engine, scheduler, gateway, recording/replay and extension interfaces.
- `src/quorum/packs`: existing toy and market implementations.
- `src/quorum/experiments/e1`: existing E1 scenario, policies, and reports.
- `src/quorum/storage`: backend contract, file and PostgreSQL/MinIO implementations, portable transfer, and initial storage adapters.
- `src/quorum/services`: backend-neutral results, analysis, and maintenance services.
- `db`: migration setup, ledger, squashing, and SQL catalog.
- `tests`: original engine/market/E1/E2E suites plus storage/migration suites.

One `pyproject.toml` and lockfile install the engine, plugins, storage, services, and migration tooling. PostgreSQL/MinIO clients remain optional with `--extra postgres`. Engine and scenario configuration remain separate from storage YAML and `.env` credentials. Existing legacy run-directory APIs remain supported until the backend integration is completed; consolidation alone does not switch those recording paths.

## Revised implementation phases

1. Consolidate and verify the existing code, packaging, documentation, and tests.
2. Implement a backend recorder satisfying the existing `CommitSink.append` interface and existing model gateway's `record_sink`. Preserve the engine's publication ordering and stable storage retries.
3. Route existing runner lifecycle, manifests, artifacts, and metrics through backend-neutral orchestration, preserving plugin construction and artifact exporters.
4. Add backend-based exact replay through the existing `ReplayVerifier`, codec, recorded gateway, and compatibility checks; preserve legacy replay as an explicit compatibility path.
5. Wire CLI and paired experiments to the injected store, retaining failed/missing arms and avoiding direct persistence in consumer code.
6. Run the complete existing engine/market/E1 tests and new full engine/backend E2E suites against file and live PostgreSQL/MinIO.

Each implementation phase requires two bug sweeps, tests, fixes, and a commit before the next. Finish with two additional system sweeps and the full E2E gate. Do not rebuild the engine or change E1 mechanics to fit storage.

## Consolidation validation

Before package relocation, the combined engine/core/toy and local storage gate passed 255 tests and 20 subtests; one remote-only case was explicitly skipped. Post-relocation validation is recorded below when complete. Historical E1 results are retained as historical evidence, not claimed as a new backend-integration run.

After relocation the same gate passed **255 tests and 20 subtests**, with the one remote-only skip. The complete storage suite then passed **88 tests and 20 subtests against file and live PostgreSQL/MinIO**, preceded by **13 passing PostgreSQL migration integration tests**. Both migration catalog entries validate. Original engine, market, E1, and runner source is unchanged from `1aeae59`.

Consolidation sweep 1 checked upstream history, missing local work, merge conflicts, duplicate package names, and rewritten imports. Sweep 2 checked wheel contents, installed-wheel execution, entry points, code boundaries, lint, and typing. `ruff check src/quorum` passes. `mypy src` passes across 71 source files: the original engine/scenario code remains strict; the existing storage/services/admin modules use explicitly configured gradual typing rather than claiming they were already fully annotated. A wheel installed in an isolated target successfully executed the existing toy engine and file backend. Generated environments, secrets, containers, and test artifacts remain untracked.

## Phase 2 — Existing recording hooks

`BackendRecorder` implements the existing engine's commit sink and model gateway record sink using public backend calls. It records an initial boundary, exact codec-encoded engine commits, and model evidence before consumption. Sweep 1 injected failed writes and lost commit acknowledgements; the engine's state/queue remain unpublished until a successful receipt. Sweep 2 checked lost model acknowledgements, repeated request identity, and visibility: providers are not called again on storage retries and raw events containing private views are researcher-only. The gate passed 45 recorder, original engine/model, and architecture tests. No existing engine mechanism was replaced.

## Phase 3 — Run lifecycle

`EngineRuns` resolves existing plugins, separates scientific config from legacy output paths, creates run ownership, records manifests, preserves plugin artifact exports, and finalizes metrics/status only after required outputs exist. Sweep 1 checked exact original toy hashes, result values, failed runs, and metric definition reuse across service instances. Sweep 2 injected required-artifact/storage failures and checked media types; incomplete recording is never labeled completed. Ten combined lifecycle/recording/architecture tests passed; lint and type checks pass. Existing legacy runner behavior is unchanged.

## Phase 4 — Exact backend replay

`EngineReplay` reconstructs the original engine from stored scientific configuration and recorded model responses, then uses its existing `ReplayVerifier` for every commit. Sweep 1 tested provider-free replay and corrupted/missing commits, calls, event projections, and artifacts. Sweep 2 checked code/runtime provenance, initialization, engine-to-storage event projection agreement, and reproducible failed runs. Fourteen combined replay/recording/architecture tests passed; lint and type checks pass. Incomplete runs fail explicitly with their last durable boundary.

## Phase 5 — CLI, experiments, and reports

`quorum store` is the composition root: it reads scientific YAML separately from storage YAML, selects the backend once, and injects it into run/replay/experiment services. Legacy directory commands remain for existing recordings. `EngineExperiments` persists expected arms before execution, builds fresh existing engines per arm, and retains failed/missing outcomes. Scenario extensions now have a logical-artifact-reader report interface. E1's existing report calculations are shared by legacy and backend paths, with no new scoring implementation.

Sweep 1 checked CLI validation without storage side effects, paired isolation, exact replay, and report equivalence. Sweep 2 injected an arm failure, checked missing completed outputs, and made interrupted-experiment reports read current run statuses. The gate passed 57 new and original extension/experiment/E1 tests; lint and type checks pass.
