# Using run storage

See [critical analysis and archives](critical-analysis.md) for the two-tier
publication policy, indexed metrics, on-demand history materialization and
legacy backfill commands. Apply migration `0010_critical_analysis` before using
this version against PostgreSQL.

The runner, UI, and analysis code depend on `StorageBackend` and typed models. Select the implementation only at application startup with `create_backend(load_config("config.yaml"))`. Do not branch on backend type or access private attributes in application code. Architecture tests enforce that recording, replay, and service adapters do not import SQL/S3/filesystem implementations.

## File mode

The existing engine, toy/market packs, and E1 experiments use the backend through these commands. Run and experiment commands return stored UUIDs for subsequent replay/report operations:

```powershell
uv run quorum store validate --config configs/toy.yaml --storage-config config.yaml
uv run quorum store run --config configs/toy.yaml --storage-config config.yaml
uv run quorum store replay --run <run-uuid> --storage-config config.yaml
uv run quorum store experiment --config configs/e1/e1_scripted.yaml --seeds 0:1 --storage-config config.yaml
uv run quorum store report --experiment <experiment-uuid> --storage-config config.yaml
```

Use `uv run --extra postgres` for the remote backend. Validation is offline and creates no store. Scientific YAML is separate from storage YAML; legacy `engine.recording_path` is excluded from stored scientific configuration. The existing `quorum run/replay/experiment/report` directory-based commands remain explicit compatibility paths for older recordings. New backend recording does not dual-write those legacy journals.

`storage.backend: file` is the default. `uv sync` installs the local dependencies; it does not require PostgreSQL or S3 clients. The configured root is resolved relative to YAML. Engine execution records to one append-only raw stream per run, then ingests the closed recording into query tables in one catalog transaction. The original bytes remain available as `recording.raw.jsonl`. Active recordings do not scan or compact the catalog. Direct catalog operations retain process locking, checksums, durable replacement and automatic compaction. See [raw recording, query publication and recovery](raw-recording.md).

```python
from quorum.storage import create_backend, load_config
from quorum.storage.models import Episode, Experiment, Run, CommitBatch, Event
from quorum.storage.recording import RecordingAdapter
from quorum.services.results import ResultsService

with create_backend(load_config("config.yaml")) as storage:
    experiment = Experiment(name="example", scenario="toy")
    episode = Episode(experiment_id=experiment.id, episode_key="seed-1", seed="1")
    run = Run(experiment_id=experiment.id, episode_id=episode.id)
    storage.create_experiment(experiment, key="create-experiment")
    storage.create_episode(episode, key="create-episode")
    storage.create_run(run, key="create-run")
    recorder = RecordingAdapter(storage, run.id)
    batch = CommitBatch(run_id=run.id, seq=1, expected_revision=1,
                        sim_time_us=1, state_hash="domain-calculated-hash",
                        events=[Event(sim_time_us=1, type="tick")])
    receipt = recorder.commit(batch, {"tick": 1}, key="commit-1")
    storage.finalize_run(run.id, "completed",
                         expected_revision=receipt.result["revision"], key="finish")
    results = ResultsService(storage)
    print(results.inspect(run.id))
```

Keep request objects and idempotency keys stable when retrying. A retry with changed content fails. Recording receipts precede publication of candidate simulation state. The example hash is illustrative; the engine must calculate and verify its canonical state hash. `ReplayAdapter` accepts deterministic transition/hash callbacks and recorded model responses, never a live model client.

Scientific configs exclude deployment settings and credential fields. Run annotations use registered namespaces from YAML. Known metric values are separate from explicit missing outcomes. `AnalysisService` provides compatible paired descriptive summaries with episode-level weighting; it does not invent confidence intervals or run a second scientific scoring implementation.

## PostgreSQL/MinIO mode

Install `uv sync --extra postgres`. Configure the PostgreSQL and MinIO sections in YAML and put runtime and migration credentials in `.env` using the separate names in `.env.example`. Set `storage.backend: postgres_minio`. Follow [database setup](../db/README.md) to apply migrations with the migration role. Provision a private bucket and match the configured versioning setting; startup verifies it and never silently falls back to files. The backend does not provision production accounts, grants, or buckets.

Runtime credentials belong only to trusted backend processes. The UI browser receives neither credentials nor object keys. The first implementation proxies authorized artifact bytes through the backend rather than issuing presigned URLs. `AccessContext` is supplied by trusted application authorization, not by browser request bodies; full team/tenant account management remains deferred.

Both backends have the same domain behavior. PostgreSQL provides indexed run/event queries, relational constraints, and multi-host locking. Its initial mutation implementation serializes store transactions and is intended for correctness and moderate research workloads, not unmeasured high throughput.

## Maintenance and deletion

Deletion returns a pending receipt until physical cleanup succeeds. Poll `get_operation(key)`; do not translate pending into deleted. Shared bytes remain until their final logical reference is removed. Parent/checkpoint/analysis dependencies block deletion unless explicitly included. `MaintenanceService.tick()` or the CLI runs backend-owned reconciliation and cleanup; schedule it regularly in the hosting application. A configured orphan grace period protects in-flight operations.

```powershell
uv run python -m quorum.storage --config config.yaml health
uv run python -m quorum.storage --config config.yaml maintain
```

Use `uv run --extra postgres` for remote mode. An unavailable service produces a typed error, and pending work is retained. Reconciliation reports missing/corrupt referenced bytes without silently discarding research. Automatic retention, tombstone expiry, distributed file access, compression, and presigned download URLs are not enabled in this first implementation. Cleanup tombstones are retained for recovery/audit; configure production backup/retention policies separately.

Checkpoint manifests use kind `checkpoint_manifest` and UTF-8 JSON of the form `{"schema_version":1,"artifacts":["<artifact-id>"],"components":{}}`. Its artifact list must exactly match `ArtifactSpec.dependencies`. Register a checkpoint only at a matching committed boundary and with declared engine capabilities. Storage metadata does not itself implement engine restoration.

## Switching stores

Export/import uses bounded portable ZIP bundles, preserving scientific identities, graph dependencies, and canonical hashes while remapping physical blob locations. Only the administrative API accepts bundle paths; the UI/runner does not inspect bundle contents or store paths.

Imports prepare the final physical layout locally before uploading: small artifacts
are compressed into bounded chunks, and matching model-request artifacts become
byte-range views of their model records. Only the final chunks and standalone large
objects are uploaded and verified; PostgreSQL references are published atomically
after verification. There is no automatic upload-then-compact pass. Logical artifact
identities, access controls and exact bytes are preserved. `chunk_enabled`,
`chunk_target_bytes`, `chunk_member_bytes` and `chunk_max_artifacts` control packing;
`import_workers` bounds object transfer concurrency per import. Ray coordinators
import up to `execution.max_parallel_imports` run bundles concurrently (default 3);
with the default 4 object workers per import, up to 12 transfers can overlap.
Each run still has one upload pass and an atomic metadata publication.

Interrupted imports retain their original packing settings for retry. Reservations
created by older versions resume their original standalone-object layout. Explicit
compaction remains available for existing stores; a re-import does not repack
already-present artifacts. Imports still buffer the bounded bundle in memory.

```powershell
uv run python -m quorum.storage --config source.yaml export data/cutover.zip
uv run --extra postgres python -m quorum.storage --config destination.yaml import data/cutover.zip --key cutover-1
```

Finish pending operations and quiesce source writers before export. Import checks all metadata and blob digests, stages object uploads with durable intents, and publishes the entire metadata graph in one transaction. Conflicting identities fail instead of overwriting records. Failed imports remain hidden and can be retried using the same key, or collected after the configured grace period. Verify counts, artifact reads, and replay boundaries before switching both runner and UI configuration. Do not dual-write stores. Rollback after destination-only writes requires reconciling those writes first.

Bundles are bounded by YAML `artifacts.max_bundle_bytes`, and individual objects by `max_upload_bytes`. This version buffers bounded imports in memory; very large imports require a future streaming/staging implementation. Unknown schemas are rejected. File schema upgrades and compaction publish durable snapshots before reclaiming prior journal files; corrupted published transactions fail closed.

## Tests

```powershell
uv run pytest -q
uv run --extra postgres python -m tests.run_services --config data/services.yaml -q
```

For service tests, copy `tests/services.example.yaml` to `data/services.yaml` and set its Docker command for the host. On Windows with Docker inside WSL, use `[wsl, -d, Ubuntu, --, docker]`. Tests create fresh secrets, containers, database schemas, and private object prefixes; all containers are stopped afterward. An isolated Docker configuration can be supplied in that command if saved registry credentials prevent public pulls. No existing application database is used. The pinned MinIO image is a test fixture, not a production deployment recommendation.

`tests/test_storage_e2e.py` runs the same complete batch lifecycle against both backends: multiple episodes/continuations, recorded model calls, durable commits, state, metrics, checkpoint branching, UI reads, deterministic replay, portable transfer, dependency protection, and whole-batch deletion. To run just these suites with fresh services:

```powershell
uv run --extra postgres python -m tests.run_services --config data/services.yaml tests/test_storage_e2e.py -q
```

Without service configuration, pytest explicitly skips the PostgreSQL/MinIO cases. A local-only pass is not the remote acceptance gate. The service harness always also checks migration initialization, rollback, concurrency, and squashed-history adoption/resume.

## Scope of this implementation

The storage foundation and existing engine, market, and E1 integration are implemented. `quorum store` runs, records, replays, and reports through the injected backend; the original directory commands remain available for existing recordings. The read-only frontend is implemented; see [UI usage](ui-usage.md). Engine restore/execution fencing, automatic abandoned-run detection, workload sizing/latency targets, production grants/backups, and streaming imports remain separate work. Mark interrupted runs explicitly as `incomplete`; storage cannot infer that a remote runner has died without an engine lease protocol. Apply database migrations during exclusive maintenance, before serving traffic. The file upgrader rejects ordinary writes until its older logical schema is upgraded.

`tests/test_engine_backend_e2e.py` exercises the actual engine with toy, market, and E1 profiles on both stores, including provider-free replay, original artifact equivalence, portable transfer, and cleanup. E1 backend fixtures cover the 17-interval golden window; the original `tests/e2e` suite separately covers full 50-interval E1 runs. Metric definitions survive transfer and can be registered again with the same identity and scientific fields; their meaning cannot be changed in place.


Execution stores operational `timing.json` separately from scientific results.
It reports model wait, retry wait, storage API calls/time and remaining execution
time. E1 validation records replay timing separately. These measurements do not
participate in deterministic state hashes or result comparisons; see the
[performance investigation](file-store-performance.md).


For deletion lock contention, see [bounded record cleanup](storage-locking.md).
Shared-payload reclamation releases its writer lock between batches; logical
deletion and dependency validation remain atomic.

For experiment-owned folders, background SQL/prefix deletion, exact model-request
views and per-run artifact backfill, see [experiment-owned storage](experiment-owned-storage.md).
