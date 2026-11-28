# Repository consolidation and engine/storage integration

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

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

One `pyproject.toml` and lockfile install the engine, plugins, storage, services, and migration tooling. PostgreSQL/MinIO clients remain optional with `--extra postgres`. Engine and scenario configuration remain separate from storage YAML and `.env` credentials. Existing legacy run-directory APIs remain supported for older recordings; `quorum store` selects backend recording explicitly.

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

## Phase 6 — Actual engine/backend end-to-end tests

The new suite runs original toy, market, and E1 campaign/oracle/fake-model profiles through both backends. Each profile compares the original engine's hash and artifact exports, reads through the result service, replays without a provider, transfers to a new file store and replays again, then deletes the owning experiment and verifies cleanup. A separate cutover case transfers file records into PostgreSQL/MinIO and checks replay and continued execution. Backend E1 cases use the valid 17-interval golden fixture, while the original E2E suite retains full 50-interval paired runs.

Sweep 1 found that importing a store preserved metric definitions but omitted their old registration receipts, preventing new runs from registering the same metrics. Registration now accepts the same ID and scientific fields while rejecting a changed definition. Regression tests cover both stores and a complete run after transfer. Sweep 2 found that the older generic recording adapter accepted pending receipts; it now publishes state only after a successful durable receipt, with pending/blocked/failed regressions. The E1 fake-model fixture was corrected to the existing valid golden horizon; engine validation was not weakened.

The phase gate passed **50 tests in 780 seconds**, preceded by **13 live PostgreSQL migration tests**. An expanded cutover check additionally executes and replays paired experiments on the destination database; this and the final file-adapter regressions passed **19 tests**, again preceded by all 13 migration tests. Source lint, typing across 76 files, and both migration catalog entries pass. The installed wheel executes the original toy engine through file storage, replays exactly, and includes a valid migration catalog.

## Final system review

The first additional sweep traced run/model publication, finalization failures, access projections, exact replay, experiment ownership, report readers, and transfer identities. The second traced migration checksums, nested baseline adoption/resume, transaction boundaries, object intents, deletion dependencies, cleanup receipts, packaging, and CLI composition. Engine loop, scheduler, gateway, and original runner code remain unchanged from the consolidated implementation. Throughput optimization, checkpoint restoration, abandoned-run leases/fencing, and the frontend remain deferred.

## Final acceptance

The complete gate on source commit `914d709` passed **581 tests and 20 subtests in 2962.04 seconds (49m22s)**, with no failures or skips. The same harness first passed **13 live PostgreSQL migration integration tests**. Both physical backends were exercised; this was not a local-only run.

Coverage includes the original framework/market/E1 regressions, all storage and migration unit tests, both batch-store E2E suites, 11 actual-engine/backend E2E cases, and the original 43 CLI E2E cases. The latter include **15 full 50-interval E1 runs and 15 exact fresh-process replays**, independent accounting/outcome checks, paired reporting, and 250 fake target model calls. No live-provider acceptance is claimed. [Verified E1 results](reports/engine-storage-e1-results.md) and [machine-readable results/provenance](reports/engine-storage-e1-results.json) are committed; large raw evidence and disposable credentials remain ignored.

Reproduce the complete gate with fresh services and a new evidence directory:

```powershell
$testFiles = (Get-ChildItem tests -Filter 'test_*.py').FullName
uv run --extra postgres python -m tests.run_services --config data/services.yaml tests/core tests/toy tests/market tests/e1 @testFiles tests/e2e --e2e-output data/engine-integration-final-e2e --junitxml data/engine-integration-final.xml -v
```

Retained local evidence: `data/engine-integration-final.log`, `data/engine-integration-final.xml`, and `data/engine-integration-final-e2e`. Source lint, typing, migration validation, installed-wheel execution/replay, and documentation link checks also passed. All six phases are complete; deferred capabilities above remain explicit.
