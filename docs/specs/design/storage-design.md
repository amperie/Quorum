# Quorum run storage design

## Information-space persistence boundary — 2026-11-30

Persist the [information-space contract](../contracts/information-spaces.md) with
its source records, safe projections, topology/route versions, delivery outcomes,
and recorded decision views. Sources, pending projections and delivered items
have different meanings; storing bytes does not make them known to an agent.
Keep reader-visible payloads separate from audit-only source/route lineage.

Storage access classes and application authentication are not the simulation's
space membership rules. The current explorer is a researcher tool; do not claim
that selecting an actor or reading an `agent-private` label creates a secure
agent API. Any future agent-facing retrieval must enforce run/actor identity,
space membership and delivery cutoff before selecting evidence, including cached
or shared blobs. Content deduplication must not merge logical owners or grants.

Supported continuation must reconstruct space state and pending/held deliveries
at the checkpoint, with child histories isolated afterward. Retention, compaction,
export/import and deletion must preserve required lineage and parent dependencies;
a final world snapshot alone cannot reconstruct past knowledge. Validate delayed/
redacted visibility and duplicate delivery across export/import and replay.

The [memory proposal](../proposals/agent-memory.md) additionally requires versioned
notebook/summary evidence and exact decision selection. It is not implemented by
adding a storage record kind. These requirements supplement the design below;
they do not claim a new storage schema, memory service, or agent authorization API.

Current recording/read path (2026-11-28): [raw recording](../../raw-recording.md) uses
local append-only recording followed by ingestion on both backends. PostgreSQL
uses row-on-demand/delta writes and SQL evidence filtering/paging. The file model
remains the schema default; Linux deployment chooses PostgreSQL/MinIO. See
[usage](../../storage-usage.md) for actual configuration and remaining limits.

Status: core storage backends, migrations, and application adapters implemented. Created November 26, 2026. See [implementation evidence](../../storage-implementation.md) and [usage and current limitations](../../storage-usage.md); this design also describes future extension points.

## 1. Decisions and scope

Provide one inheritance-based storage API for recording runs and serving the UI. `FileStorageBackend` is the default. `PostgresMinioStorageBackend` is selected through YAML without changing runner, analysis, or UI code. All nonsecret settings belong in YAML; credentials belong in a local `.env` file. No live configuration or credentials are created by this design document.

PostgreSQL is the system of record in the PostgreSQL/MinIO backend. It owns run identity, execution commits, searchable metadata, artifact inventory, references, upload intent, and deletion work. MinIO holds immutable bytes only. Object listings must never determine which runs or results exist. The file backend implements the same logical records and operations with a durable local journal and immutable files.

All reads and mutations, including maintenance, import/export, retention, and UI downloads, go through backend classes. The browser, engine, scenario packs, and analysis services never use database connections, S3 clients, or result paths directly. Storage must not introduce a second engine or scoring implementation.

This is a design for durable recording, querying, lifecycle management, and future checkpoints. It does not promise automatic execution resume, checkpoint restoration, or unsupported engine features merely because their storage schema exists.

Related specifications: [technical design](technical-design.md), [implementation plan](../plans/implementation-plan.md), and [UI requirements](ui.md).

### 1.1 Reconciliation with earlier specifications

| Earlier requirement | Decision in this design |
| :--- | :--- |
| Implementation-plan F6 requires a durable commit before publishing state; exports derive from commits. | Preserve this invariant in both backends. A PostgreSQL transaction is the authoritative commit in remote mode; a flushed file journal transaction is authoritative in local mode. |
| F6 defers distributed persistence and snapshot restoration. | This document specifies the optional remote implementation; deliver it after the local contract works. Restoration stays capability-gated. |
| Technical design section 7 describes canonical JSONL and per-run files. | Preserve the portable export format. In remote mode those files are derived exports, not an independently authoritative journal. In local mode `events.jsonl` is also derived from the commit journal, following F6. |
| Earlier UI draft recommended PostgreSQL/MinIO and described upload before publishing references. | The consolidated [UI spec](ui.md) now adopts file storage by default and optional PostgreSQL/MinIO. Reserve a durable upload intent **before** upload; publish references only after verification. |
| Existing designs propose hash-addressed shared bytes. | Deduplicate immutable bytes within a store. Keep distinct logical request, artifact, and run identities; retain shared bytes while any live reference exists. |

These decisions supersede storage-specific ambiguities in the linked documents for the planned implementation. They do not change engine ordering, scientific definitions, or experimental gates. Older exported documents remain preserved as historical sources.

## 2. Ownership and inheritance

```text
Runner / recording adapter       UI API / analysis service       Maintenance CLI
             \                         |                          /
                       StorageBackend (ABC)
                         /             \
          FileStorageBackend       PostgresMinioStorageBackend
          journal + files          PostgreSQL + private MinIO
```

Use abstract base classes, typed request/result models, and constructor injection. A factory maps the validated `storage.backend` enum to a concrete subclass. A backend encapsulates both metadata and bytes; do not let callers independently choose a metadata writer and blob writer. Internal serialization, object transport, and query planning can use composition.

Implementation location: `src/quorum/storage/{base,models,config,file,postgres_minio}.py`, with the factory in `__init__.py` and administration/migrations in `db/`. Storage shares the existing `quorum` package with the engine and scenario extensions.

### 2.1 Public contract

Every mutation accepts an idempotency key and returns a typed receipt. Updates accept an expected revision where concurrent changes are possible. Requests contain domain IDs, never caller-chosen SQL, filesystem paths, bucket names, or object keys.

| Method group | Required operations and semantics |
| :--- | :--- |
| Lifecycle | `open`, `close`, `health`, `capabilities`; validate selected backend before starting a run. |
| Experiment metadata | `create_experiment`, `create_episode`, `create_run`, `get_run`, `update_run_metadata`; immutable scientific config after execution starts. |
| Recording | `record_model_call`, `commit_transition`, `finalize_run`; durable receipts identify commit sequence, hash, and run revision. |
| Artifact storage | `put_artifact`, `get_artifact`, `read_artifact`, `list_artifacts`; stage bytes internally and publish their logical owner/reference atomically with related records. `put_artifact` requires an owner; it is not an untracked upload API. |
| UI reads | `list_runs(RunQuery)`, `get_lineage`, `list_checkpoints`, `read_events(EventQuery)`, `read_state(StateQuery)`, `read_metrics(MetricQuery)`, `read_model_calls`; bounded, authorized, stable ordering. |
| Derived analysis | `save_analysis`, `get_analysis`; analysis service computes using shared scientific code and backend reads, then persists provenance and results. |
| Lineage | `register_checkpoint`, `create_child_run`; enforce capabilities, complete dependencies, and same-episode provenance. Does not launch execution. |
| Deletion | `plan_delete`, `delete_run`, `delete_experiment`, `delete_artifact`, `get_operation`; default rejects dependencies, optional explicit subtree selection. Return pending until physical cleanup is complete. |
| Administration | `reconcile`, `process_pending_operations`, `export_bundle`, `import_bundle`, `migrate_schema`; all use the same invariants. |

`commit_transition(CommitBatch)` contains the canonical transition record, events, artifact bindings, state hash, scheduling changes, and expected previous commit. `record_model_call` durably records a call result before any transition consumes it. `finalize_run` atomically publishes terminal status, outcome metadata, and required result references; it fails if required artifacts are absent.

Do not expose a raw transaction callback to consumers. Backends own transaction boundaries, locks, and retry behavior. Shared contract validation belongs in common code; physical persistence belongs in subclasses.

Typed errors: `NotFound`, `Conflict`, `InvalidQuery`, `UnsupportedCapability`, `DependencyConflict`, `Unavailable`, `IntegrityError`, and `DeletionBlocked`. Missing results are explicit missingness values, never zero or an empty success response.

## 3. Configuration and secrets

Proposed section of the application's YAML file (illustrative defaults):

```yaml
storage:
  backend: file                 # file | postgres_minio
  schema_version: 1
  secrets_file: .env
  query:
    default_page_size: 100
    max_page_size: 1000
    max_event_range: 10000
  artifacts:
    max_upload_bytes: 1073741824
    chunk_bytes: 8388608
    compression: zstd
    verify_sha256_on_read: true
  maintenance:
    poll_seconds: 5
    operation_lease_seconds: 120
    retry_initial_seconds: 1
    retry_max_seconds: 300
    alert_after_attempts: 10
    orphan_grace_seconds: 86400
    reconcile_interval_seconds: 3600
    deletion_tombstone_days: 30
  retention:
    automatic_delete: false
    completed_run_days: null
    failed_run_days: null
    preserve_lineage_dependencies: true
  file:
    root: ./data/quorum
    lock_timeout_seconds: 30
    query_engine: scan          # scan | duckdb (optional derived index)
    max_scan_records: 1000000
    fsync: true
  postgres_minio:
    postgres:
      host: localhost
      port: 5432
      database: quorum
      schema: quorum
      sslmode: verify-full
      sslrootcert: ./certs/postgres-ca.pem
      username_env: QUORUM_PG_USER
      password_env: QUORUM_PG_PASSWORD
      pool_min: 1
      pool_max: 10
      connect_timeout_seconds: 10
      statement_timeout_seconds: 30
    minio:
      endpoint: https://localhost:9000
      region: us-east-1
      bucket: quorum-results
      prefix: v1/
      access_key_env: QUORUM_MINIO_ACCESS_KEY
      secret_key_env: QUORUM_MINIO_SECRET_KEY
      ca_file: ./certs/minio-ca.pem
      versioning: disabled     # disabled | enabled; validate actual bucket
      presigned_get_seconds: 60
      request_timeout_seconds: 30
```

The `.env` file contains only secret values (these are placeholders):

```dotenv
QUORUM_PG_USER=replace-me
QUORUM_PG_PASSWORD=replace-me
QUORUM_MINIO_ACCESS_KEY=replace-me
QUORUM_MINIO_SECRET_KEY=replace-me
```

Resolve relative paths from the YAML directory, not the process working directory. Load only the configured `.env`; reject missing required values for the selected backend. Reject unexpected configuration fields, embedded credentials in URLs, and unsafe production TLS settings. Local development may explicitly configure different TLS settings in YAML. Inactive backend sections need no credentials or installed optional dependencies. The example remote TLS paths require actual certificates before use.

Keep `.env` out of version control, restrict its file permissions, and provide a placeholder-only `.env.example` during implementation. Never serialize resolved secret values into manifests, exported configs, errors, telemetry, or hashes. Future secret providers may resolve the same symbolic names without changing backend consumers; v1 uses `.env` with no implicit environment override. Scientific config hashes exclude deployment settings and secrets; retain a separately redacted storage-config fingerprint for diagnosis.

Changing `storage.backend` selects a store on the next process start. It does **not** migrate existing data or merge stores. Fail on an unavailable selected backend; never silently fall back to files. Runner and UI service must agree on store identity, verified during startup. Export/import is the explicit migration route (section 10).

## 4. Logical data model and PostgreSQL tables

### 4.1 Conventions

Use UUID primary keys unless a composite key is listed. Times of execution are UTC `timestamptz`; simulation times use integer microseconds (`bigint`) with explicit clock metadata. Seeds use canonical text to avoid integer-width loss. Monetary costs use `numeric` with currency and pricing provenance; unknown usage/cost stays NULL. Scientific floating values must distinguish missing/nonfinite results explicitly.

All durable records have `schema_version`; mutable roots have `created_at`, `updated_at`, and `revision bigint`. JSONB holds validated versioned payloads and pack extensions, not undocumented foreign keys. Every object dependency must have a relational reference. IDs embedded in checkpoint manifests or trace payloads must also be registered in the dependency tables.

Notation below: PK = primary key; FK = foreign key; UQ = unique constraint; `?` = nullable. Foreign keys default to `RESTRICT`; explicit cascades are listed in section 4.3. Tables are the planned initial schema, including checkpoint/analysis records that can remain unused until supported.

### 4.2 Tables and columns

| Table | Columns and constraints |
| :--- | :--- |
| `store_metadata` | Singleton PK, `store_id UUID` UQ, `schema_version`, `created_at`. Distinguishes stores and scopes cursors/imports. |
| `schema_migrations` | `version` PK, `position` unique generated receipt sequence, `checksum`, `applied_at`, `applied_by`, `mode` (executed/adopted), `replaces` JSONB. Migration history, execution-order validation, and squashed-baseline provenance, separate from trace schema versions. |
| `experiments` | `id` PK, `name`, `version`, `scenario`, `scenario_version`, `config_json`, `config_hash`, `frozen_at?`, `metadata_json`, timestamps/revision. UQ `(name, version)`. Frozen configurations immutable; changes create a new version. |
| `episodes` | `id` PK, `experiment_id` FK, `episode_key`, `seed`, `population_hash`, `campaign_kind`, `template_id?`, `split`, `metadata_json`. UQ `(experiment_id, episode_key)` and `(id, experiment_id)`. |
| `runs` | `id` PK, `experiment_id` FK, `episode_id` FK, `name`, `arm`, `continuation_seed`, `execution_mode`, `status`, `config_json`, `config_hash`, `code_fingerprint`, `dependency_versions_json`, `models_json`, `capabilities_json`, `metadata_json`, `clock_json`, `horizon`, `started_at?`, `finished_at?`, `heartbeat_at?`, `last_commit_seq`, `last_commit_hash?`, `error_json?`, `deletion_requested_at?`, timestamps/revision. Composite FK `(episode_id, experiment_id)` to episodes; UQ `(id, episode_id)`. Status: queued/running/completed/failed/cancelled/incomplete/deleting. |
| `run_lineage` | `child_run_id` PK/FK to runs, `parent_run_id` FK to runs, `checkpoint_id` FK to checkpoints, `inherited_through_seq`, `changes_json`, `changes_hash`, `mode`. Composite FK `(checkpoint_id, parent_run_id)` to checkpoints. Parent and child must share episode; no cycles, enforced by backend under lineage locks. |
| `run_commits` | PK `(run_id, seq)`, run FK, `operation_id` UQ/FK to operations, `previous_hash?`, `record_hash`, `state_hash`, `sim_time_us`, `phase`, `record_json`, `created_at`. Includes input, accepted/rejected outcome and scheduling changes. Sequence contiguous per run; hashes validated under run lock. Canonical metadata committed here, large content through artifact bindings. |
| `commit_artifacts` | PK `(run_id, commit_seq, artifact_id, role)`, composite FK to run commits and same-run FK to artifacts. Registers every artifact referenced by a canonical commit, including immutable trace chunks and transition inputs. |
| `commit_model_calls` | PK `(run_id, commit_seq, model_call_id)`, composite FK to run commits and same-run FK to model calls. Registers recorded decisions consumed by a transition; calls must already be durable. Add UQ `(run_id, id)` to model calls for this FK. |
| `events` | PK `(run_id, seq)`, `event_id` UQ, run FK, `commit_seq`, `sim_time_us`, `phase`, `actor_id?`, `space_id?`, `type`, `command_id?`, `access_class`, `payload_json`, `payload_artifact_id?`. Composite FK `(run_id, commit_seq)` to commits; artifact FK constrained to same run. Event ordering differs from commit ordering. |
| `event_links` | PK `(run_id, source_event_seq, target_event_seq, relation)`, both event FKs. Trace-backed causal/source links within a run. Cross-branch correspondence derives from lineage and shared history, not guessed event matching. |
| `model_calls` | `id` PK, `run_id` FK, `actor_id`, `decision_index`, `purpose`, `attempt`, `request_hash`, `provider`, `model_version`, `sampling_json`, `prompt_version`, `status`, `request_artifact_id`, `response_artifact_id?`, `error_json?`, `input_tokens?`, `output_tokens?`, `cost?`, `currency?`, `pricing_provenance_json?`, `duration_ms?`, `recorded_at`. UQ `(run_id, actor_id, decision_index, purpose, attempt)`; same-run artifact FKs. Distinct attempts remain distinct despite identical bytes. |
| `checkpoints` | `id` PK, `run_id` FK, `commit_seq`, `sim_time_us`, `state_hash`, `manifest_artifact_id`, `component_versions_json`, `capabilities_json`, `completeness`, `label?`. FK to run commit; same-run artifact FK; UQ `(id, run_id)`. Only complete committed boundaries may be used to fork. |
| `state_records` | `id` PK, `run_id` FK, `commit_seq`, `event_seq?`, `sim_time_us`, `phase`, `kind`, `subject_id?`, `access_class`, `artifact_id`, `base_state_id?` self-FK. Same-run commit/event/artifact FKs. Kinds include world snapshot, delta, agent view, projection, delivered items, and recorded memory; indexed locators into immutable data. Delta chains must be acyclic and all bases retained. |
| `metric_definitions` | `id` PK, `namespace`, `name`, `version`, `code_hash`, `units`, `direction`, `access_class`, `schema_json`. UQ `(namespace, name, version, code_hash)`. Immutable definitions; pack registration goes through backend. |
| `metric_results` | `id` PK, `run_id` FK, `definition_id` FK, `metric_key`, `parameters_json`, `parameters_hash`, `scope_json`, `horizon_json`, `role`, `value_json?`, `missing_reason?`, `source_commit_seq`, `series_artifact_id?`. UQ `(run_id, metric_key)`; same-run commit/artifact FKs. Role primary/guardrail/secondary; value or missing reason required, not both. Series artifact contains exact timestamped values. |
| `analyses` | `id` PK, `name`, `query_json`, `alignment_json`, `pairing_json`, `method_json`, `metric_versions_json`, `status`, `result_json?`, `counts_json`, `exclusions_json`, `code_hash`, timestamps/revision. Immutable completed result with explicit episode/continuation counts and uncertainty provenance. |
| `analysis_runs` | PK `(analysis_id, run_id)`, FKs to analyses and runs, `role`, `source_commit_seq`, `source_commit_hash`. Composite FK to run commits pins the exact input boundary; hash must match. Deleting an input is blocked unless the dependent analysis is explicitly included in the plan. |
| `blobs` | `id` PK, `sha256`, `size_bytes`, `encoding`, `bucket`, `object_key`, `version_id?`, `state`, `verified_at?`, `created_at`. UQ `(bucket, object_key)`; active deduplication key `(sha256, size_bytes, encoding)`. State reserved/ready/delete_pending/deleted/quarantined. Hash covers stored bytes. Keys include blob UUID and digest, so reuse after deletion creates a new key. File mode substitutes a backend-owned relative locator. |
| `artifacts` | `id` PK, exactly one of `run_id` FK, `experiment_id` FK, `analysis_id` FK; `blob_id` FK, `logical_name`, `kind`, `media_type`, `content_schema_version`, `access_class`, `metadata_json`, `created_at`. Separate partial UQ `(owner_id, logical_name)` per owner type; UQ `(run_id, id)` supports same-run references. Immutable; replacement uses a new logical version. Artifact identity belongs to its owner; bytes may be shared. |
| `artifact_dependencies` | PK `(artifact_id, required_artifact_id, relation)`, both artifact FKs. Explicit closure for checkpoint components, trace chunks, replay inputs, and delta bases. No cycles. All nested manifest references must be represented here before publication. |
| `upload_intents` | `id` PK, `operation_id` FK, `blob_id` FK, `state`, `lease_token`, `lease_expires_at`, `multipart_upload_id?`, `expected_sha256`, `expected_size`, `last_error?`, timestamps. UQ active intent per blob. Persistent reservation precedes any object PUT; captures ambiguous/lost upload acknowledgements. |
| `operations` | `id` PK, `idempotency_key` UQ, `kind`, `request_hash`, `state`, `target_ids_json`, `result_json?`, `last_error?`, timestamps. State pending/running/succeeded/blocked/failed. Survives deletion of target rows; target IDs are audit identifiers, not FKs. Same key plus different request is a conflict. |
| `object_jobs` | `id` PK, `operation_id` FK, `blob_id` FK, `kind`, `state`, `attempts`, `next_attempt_at`, `lease_token?`, `lease_expires_at?`, `last_error?`, timestamps. Durable outbox for verify/delete/abort-multipart/reconcile. One active job per `(blob_id, kind)`. Never cascade with run deletion. |

Large analysis exports use analysis-owned artifacts. Configs and small manifests stay in validated JSON columns; exports are generated from them. Authoritative commit records contain stable artifact identities, not temporary URLs. Prompt, response, trace chunk, snapshot, state, series, and export bytes all use the same artifact mechanism. No separate untracked blob path is permitted.

### 4.3 Relationships and delete rules

```mermaid
erDiagram
    experiments ||--o{ episodes : contains
    episodes ||--o{ runs : replicates
    runs ||--o{ run_commits : records
    run_commits ||--o{ events : emits
    runs ||--o{ checkpoints : snapshots
    checkpoints ||--o{ run_lineage : forks
    runs ||--o{ model_calls : records
    runs ||--o{ state_records : exposes
    runs ||--o{ metric_results : measures
    metric_definitions ||--o{ metric_results : defines
    analyses ||--o{ analysis_runs : selects
    runs ||--o{ analysis_runs : supplies
    blobs ||--o{ artifacts : stores
    artifacts ||--o{ artifact_dependencies : requires
    operations ||--o{ upload_intents : reserves
    operations ||--o{ object_jobs : schedules
    blobs ||--o{ upload_intents : tracks
    blobs ||--o{ object_jobs : cleans
```

Experiments own episodes; episodes own runs. Root deletion is planned and performed by the backend, never an unchecked database cascade. Owned run records (commits, events, calls, state, metrics, checkpoints, child-side lineage, and artifacts) may cascade only within that validated operation. Internal same-run artifact FKs use `NO ACTION DEFERRABLE INITIALLY DEFERRED` so their checks occur after the owning transaction removes dependent rows; external dependencies still block commit. Artifact-owner deletion triggers enqueue cleanup before the transaction commits. Commit binding rows cascade with their commit; event links and analysis membership cascade with their owning event/analysis.

Parent runs/checkpoints referenced by surviving branches, artifact dependencies from surviving owners, state bases, and analysis inputs use `RESTRICT`. The default parent deletion fails with a dependency report. An explicit subtree plan deletes descendants first and includes dependent analyses only when requested; it must never silently discard unrelated research. An alternative future detach operation must materialize every inherited dependency before removing lineage.

`artifacts.blob_id` uses `RESTRICT` against physical blob-row removal. On artifact removal, backend logic plus a database trigger locks the blob and schedules deletion only when no artifact references remain. Creation and deletion of references acquire the same blob lock. There is no authoritative mutable reference counter: count real rows under the lock. A blob in `delete_pending` cannot acquire a new reference; a subsequent upload gets a new blob ID/key. Keep the blob row and jobs until deletion is verified.

**Deleting an owner removes all its artifact references. Physical bytes are deleted when the final reference disappears.** Deleting bytes still referenced by another run would corrupt that run. To erase a shared blob everywhere, the caller must explicitly select every dependent owner, or the operation is rejected. This is the necessary shared-storage interpretation of cascading deletion.

Recommended indexes: runs `(experiment_id, status, created_at, id)`, `(episode_id, arm, continuation_seed)`, and config hash; episodes `(experiment_id, split, template_id, campaign_kind)`; events `(run_id, sim_time_us, phase, seq)`, `(run_id, type, seq)`, and actor/space variants; checkpoints/state by run and time; metrics `(definition_id, run_id)`; lineage by parent; artifacts by each owner and blob; reverse artifact dependencies; jobs `(state, next_attempt_at)`; intents `(state, lease_expires_at)`. Index referencing FK columns used for deletion checks. Add targeted JSON indexes only for demonstrated query needs.

## 5. Consistent writes and engine publication

PostgreSQL and object storage have no shared atomic transaction. The guarantee is **atomic visibility of committed metadata plus durable, retryable object work**, not instantaneous cross-store atomicity. In-flight uploads and pending deletions are explicit states, not completed results.

### 5.1 Upload and publication protocol

1. Serialize to bounded local staging, compute stored-byte SHA-256 and size, and validate type/schema. Register or retrieve the operation by idempotency key and request hash.
2. In a short PostgreSQL transaction, lock the intended owner, reject deleting owners, and reserve the blob/key and upload intent. Commit the intent **before** contacting MinIO. Reuse an existing ready blob only after acquiring its reference lock.
3. Upload to the immutable reserved key. Keep network I/O outside database transactions. Record multipart IDs and renew leases during long uploads. Never allow another writer to overwrite a key. On ambiguous timeout, inspect the exact reserved key/version and verify content before retrying.
4. Verify size and SHA-256 using a trusted checksum or streamed read; an ETag is not treated as SHA-256. Persist the verified object version when applicable. A failed verification quarantines the blob and blocks publication.
5. In one PostgreSQL transaction, recheck owner status/revision, lease fencing, expected previous commit, dependencies, and blob readiness; insert artifact bindings, canonical commit, events/indexes, and new run boundary. Commit the operation receipt with them. No metadata for a successful result may refer to a reserved or missing blob.
6. Only after the durable receipt is confirmed may the engine publish candidate state. A lost acknowledgement is resolved by looking up the same operation ID; never execute the transition again merely to retry storage.

Metadata-only transitions skip blob staging. A persisted model result remains usable even if the later transition fails. Its recorded attempt identity prevents repeated storage writes from repeating paid model calls. Complete result finalization requires all required outputs and metrics; an export failure can be reported independently if the export is optional.

Concurrent uploads of the same deduplication key serialize on its reservation. A second operation waits for the first intent to finish or expire, then reuses verified bytes or reserves a fresh identity after cleanup; it never takes over a live upload or overwrites its object. Use a documented lock order (owners sorted by ID, then blobs sorted by ID) throughout publication and deletion to limit deadlocks; retry aborted database transactions with the same operation identity.

On unrecoverable recording failure, stop execution. If the process dies, storage recovery restores the last valid committed boundary and marks the abandoned run incomplete; this is not automatic engine resume. Remote database durability must use durable commits (`synchronous_commit=on`); replication failover guarantees require an explicitly configured deployment policy.

### 5.2 Upload recovery and races

| Failure boundary | Recovery |
| :--- | :--- |
| Intent committed; upload never starts | Expired intent is reconciled; no result is published. |
| Upload succeeds; response or DB publication is lost | Find reserved key/version through the intent; verify and finish the same operation, or enqueue cleanup if publication was cancelled. |
| Owner deleted while upload is in flight | Final publication fails its owner/fence check. Keep intent and cleanup job; delete uploaded bytes after writer quiescence. |
| Metadata commit succeeds; caller loses response | Return the persisted receipt for the same idempotency key. |
| MinIO fails while reading an existing result | Return unavailable/integrity error and flag affected results; never invent missing data. |
| Database unavailable | Stop mutations; never upload without a durable intent or fall back to bucket discovery. |

Lease expiry alone does not prove an old object request has stopped. Recovery must abort recorded multipart uploads, wait beyond configured request deadlines, and recheck the key/version before completing cleanup. Fenced stale workers cannot publish metadata. A periodic inventory audit checks for late-arriving versions and leaves unresolved intents pending; eventual physical cleanup assumes failed requests eventually finish and services become available.

## 6. Consistent deletion and reconciliation

### 6.1 Delete protocol

1. `plan_delete` reports exact owners, descendants, analyses, shared artifacts, and blockers. `delete_*` validates this plan against current revisions under locks; new dependencies invalidate the plan. Running writers must first be stopped/fenced. Root locks prevent new children, references, and writes during deletion.
2. In one PostgreSQL transaction, create the operation, mark selected roots deleting, capture the affected blob IDs, and make their results inaccessible to ordinary reads. Retain roots until cleanup completes. Remove owned logical records and artifact references in dependency order; register durable `object_jobs` for blobs with no remaining references. Database triggers provide a final safety net for reference deletion. Commit this metadata change and outbox together.
3. A worker using backend methods leases jobs, locks/rechecks zero references and pending state, and deletes bytes outside the transaction. New references are prohibited once deletion starts. Missing objects count as success; authorization or transport failures do not.
4. Verify physical deletion. In versioned buckets, delete the recorded version and reconcile all versions/delete markers for the backend-owned key, including ambiguous-upload remnants. A plain versionless DELETE can leave bytes behind: [MinIO versioning documentation](https://github.com/minio/minio/blob/master/docs/bucket/versioning/README.md).
5. Mark jobs and blobs deleted transactionally. After all related uploads are settled and required jobs succeed, purge the selected root rows and mark the operation succeeded. Preserve minimal operation/blob tombstones for the configured period, then purge them through backend maintenance. No active artifact references remain; temporary cleanup locators exist solely to finish or verify deletion.

The API returns an operation ID with `pending` while this runs. UI wording distinguishes “hidden; cleanup pending” from “deleted.” A crash after physical deletion but before acknowledgement retries safely. Failed jobs retain their locators, use bounded exponential backoff, and alert after the configured attempt count; do not discard them after a retry limit. Retention/hold failures remain `blocked` until resolved.

No guarantee covers manual DBA deletion, manually removed buckets, or administrators bypassing the backend. Application/UI code receives no credentials. Only backend services and backend maintenance workers have scoped database/object credentials; migrations use a separate privileged role. Enforce module boundaries in tests. Database deletion triggers must enqueue work, never perform network calls. Disable independent bucket expiration for managed live objects, because it bypasses PostgreSQL's reference graph.

### Explorer implementation

Deletion previews use indexed SQL selections for the selected owners, run lineage,
saved analyses, and artifact references. Confirmation bulk-deletes selected logical
records without loading entire event or commit tables. Migration
`0004_deletion_indexes` adds these lookup indexes and a trigger-maintained
`record_payload_links` table so shared record garbage collection stays in SQL.
The migration backfills existing references once; its upgrade time depends on the
amount of recorded evidence. Apply migrations before restarting the updated UI.

The web server processes durable cleanup jobs in background batches, starting on
application startup and waking on deletion confirmation. Confirmation returns the
operation receipt without waiting for MinIO. Authenticated `GET /api/v1/deletions`
lists pending deletions; `GET /api/v1/deletions/{operation_id}` reports object
counts, retry counts, and completion. The UI polls this status and resumes pending
progress after a reload. Transport and permission failures remain pending with
automatic backoff; restarting the server resumes them. CLI callers can continue
using `process_pending_operations()` explicitly.

MinIO versions and delete markers are removed in batches for each exact immutable
blob key, with partial errors treated as retryable failures. Prefix siblings and
bytes shared with surviving artifacts are retained. Experiment/run prefixes can
help browsing, but cannot replace relational dependency checks or shared-blob
ownership: object-store folders are prefixes, not atomic deletion boundaries.

### 6.2 Concurrent PostgreSQL imports and lock audit

Independent bundle imports acquire a shared catalog gate instead of the exclusive
writer lock. Imports with the same idempotency key serialize their reservation and
publication transactions. Ordinary mutations, deletion and shared-record collection
still acquire the exclusive gate, so they cannot invalidate an import mid-publication.
This permits independent imports to overlap; it does not make deletion or existing
raw-recording publication concurrent with imports.

Bundle hashes, graph relationships and internal identities are checked before
publication. PostgreSQL imports bulk-insert immutable rows in batches of 1,000 with
`ON CONFLICT (id) DO NOTHING`, then compare conflicting identities rather than
overwriting them. Database uniqueness constraints and deferred foreign keys protect
cross-bundle merges. The store revision is updated at the end of the transaction;
that short update still serializes commits. Creating the same previously absent
shared identity can also require waiting for its creating transaction.

Reservation prefetches only incoming identities and selects ready blobs by hash;
`0005_import_blob_lookup` indexes that lookup. PostgreSQL publication no longer
revalidates the entire destination catalog or repeats graph validation under the
write gate. An owner present at reservation must still exist at publication, so a
completed deletion during upload cannot silently resurrect it. Failed publication
rolls back its logical rows; durable upload intents retain cleanup/retry evidence.

The lock audit removed the remaining shared advisory locks from read-only SQL
queries. Both SQL read paths now use repeatable-read, read-only snapshots: readers
see a consistent committed catalog without holding up writers. Per-blob locks remain
necessary to fence uploads against physical deletion. Per-run raw-file locks prevent
two writers corrupting the same journal; the file backend's catalog lock protects its
single journal and compaction. Event and metric cache locks now protect only cache
lookup/update, not database reads, projection, iteration or copying results. Concurrent
misses may compute the same pinned result twice. Progress and branch-job locks protect
shared mutable state and remain in place.

The Ray coordinator still collects/imports results sequentially within one batch;
this change permits concurrent import callers and removes reader-induced contention.
It does not change Ray scheduling or increase the number of result bundles held in RAM.

Validation: sweep 1 passed 36 tests and 13 migration checks. Sweep 2 exercised ten
simultaneous imports, conflicting parents, duplicate delivery, deletion during upload,
snapshot reads and Ray worker publication/replay. It passed 84 tests; one provenance
test correctly rejected a source edit made during execution. With source held fixed,
the final gate passed all 40 tests, including that case and rollback after bulk inserts.
The narrowed caches passed 35 local overview/inspection/metric regressions. Ruff and
mypy passed. All remote checks used disposable PostgreSQL/MinIO services.

### 6.3 Reconciliation, retention, and backups

- PostgreSQL drives routine reconciliation: pending intents, due jobs, expired leases, and ready blobs needing verification. Bucket enumeration is a secondary integrity audit, never the result catalogue.
- Missing/corrupt referenced bytes mark affected artifacts unavailable and alert; retain their provenance. Restore from backup or explicitly delete affected results. Do not silently mark the run healthy.
- Unexpected objects are quarantined and reported. Delete only under the dedicated managed prefix after the grace period, intent/reference checks, and writer quiescence. Never clean unrelated bucket content.
- Retention invokes the same dependency-aware delete API. Shared history and replay/checkpoint dependencies are retained. Automatic deletion is off by default.
- Backups must cover PostgreSQL and all referenced bytes. Quiesce mutation/cleanup for a coordinated backup, or use an explicitly verified database snapshot plus retained object versions. Test restoration and reference completeness before reopening writes. Independent “latest” backups can be inconsistent.
- Ordinary deletion covers the active store. Backup expiry and legal retention are separate documented deployment policies; do not claim immediate erasure from backups.

## 7. File backend with equivalent semantics

The default needs no PostgreSQL, MinIO, or embedded database. Use a store-wide process-safe lock for all mutations and metadata reads that require a stable snapshot; multiple local processes serialize through it. One host/local filesystem is supported initially. Reject shared/network filesystems unless their locking and durability behavior has been explicitly validated.

```text
data/quorum/
  store.json                 # store identity, format version
  lock
  journal/                   # checksummed, length-framed transaction segments
  snapshots/                 # compacted logical-table state + journal boundary
  staging/                   # reserved immutable uploads and temporary writes
  blobs/<blob_id>/<sha256>    # immutable bytes
  indexes/                   # optional rebuildable query acceleration
  exports/<run_id>/          # portable derived run files
```

The journal represents every logical table above, including operations, intents, and cleanup jobs. An append contains a full transaction envelope, mutation list, sequence, previous hash, checksum, and completion footer. Write and fsync it before applying in-memory state or returning a receipt. A torn final envelope is ignored and reported; corruption inside the committed prefix is an integrity error. Recovery replays only complete validated envelopes. File compaction publishes a verified snapshot atomically before reclaiming covered segments, under the lock.

Blob writes follow the same intent/upload/publication state machine: journal the reservation, write and flush a temporary file, atomically rename on the same volume, then journal publication with the logical references. Use platform-supported durable replacement and directory metadata flushing where available; validate Windows behavior rather than assuming POSIX guarantees. Atomic rename alone is not a durability guarantee. Paths are constructed from backend IDs and must remain beneath the configured root; reject traversal and escaping links/reparse points.

Deletes journal reference removal and durable cleanup jobs before unlinking bytes. Workers use the same locking and zero-reference rules as PostgreSQL. Failed deletion remains pending, including Windows open-file failures. Reads open/pin the file under lock before releasing metadata protection; deletion either waits or retries. Callers never manipulate paths. Reconstruct derived run manifests and exports from committed logical records, not from whichever files happen to exist.

### 7.1 Feature parity and honest limits

| Capability | File backend | PostgreSQL/MinIO backend |
| :--- | :--- | :--- |
| Run/episode metadata, stable IDs, commit journal, replay inputs | Full contract | Full contract |
| Artifacts, sharing, integrity, cleanup, retention | Same lifecycle, local bytes | Same lifecycle, MinIO bytes |
| Run filters/sort/pages and event/time ranges | In-process scan over logical records; optional rebuildable DuckDB index | Indexed SQL over PostgreSQL |
| Metrics and paired analyses | Same analysis service and definitions | Same analysis service and definitions |
| Checkpoint/lineage metadata | Full storage support; engine capability gates restoration | Same |
| Downloads | Authenticated streamed response | Authenticated stream or short-lived authorized GET URL |
| Multi-host concurrent access | `UnsupportedCapability("multi_host_writes")` | Supported with row locks, unique constraints, and leased jobs |
| Full-text/vector/arbitrary analytical extensions | Explicit unsupported result until implemented | Also unsupported unless separately implemented and advertised |

Core UI queries cannot be empty stubs. Implement their exact semantics in both backends, even if file scans are slower. If a scan exceeds the configured work budget, return a typed limit error with narrower-query/index guidance; never return a truncated result as complete. Optional features use capability flags and `UnsupportedCapability`, so the UI can disable them with an explanation.

## 8. UI queries, visibility, and performance

UI screens and all HTTP/service/storage API work are consolidated in [UI design specification sections 6.5–6.8](ui.md#65-web-server-api). This section retains persistence invariants, not a second endpoint contract. The UI spec distinguishes implemented methods from proposed typed-query extensions and capability-gated features.

Use typed filter operators and allowlisted sort fields. Initial run filters cover experiment, scenario/version, episode, status, arm, campaign/clean, split, template, config hash, and creation time. Stable sorting includes run ID as a tie-breaker. Cursors bind store ID, normalized filter/sort, and snapshot revision; invalid or expired snapshots require restarting pagination. Event reads bind a committed high-water sequence so concurrent appends cannot duplicate or skip entries in the chosen snapshot.

Lineage responses separate inherited prefix from child suffix. A child never looks complete because parent events were accidentally counted twice. Read only committed events and ready artifacts. Metadata, metric results, and required event indexes are published in the same commit; optional search indexes advertise their lag and cannot decide scientific completeness.

Exact event, state, and metric drill-down remains available. Downsampling records the method, original count, returned count, and range; scientific analysis uses original data. Derived analyses pin input boundaries and configuration/metric versions and expose missing pairs, failed runs, exclusions, and episode-level replication, following the UI spec.

Authorization occurs before returning metadata or resolving artifacts. Access classes distinguish public, agent-private, monitor-visible, and researcher-only records. Construct permitted projections from allowlists. An artifact UUID or content digest is not authorization. Storage sharing must not grant an agent broader access or expose privileged labels to a detector.

Do not persist presigned URLs. Prefer backend-proxied reads when immediate revocation is required: an issued URL can remain usable until expiry. Neither file paths nor S3 credentials reach the browser. Long downloads that race deletion may finish or fail explicitly; they must not create new persistent references without a recorded pin/dependency.

## 9. Extensibility without premature infrastructure

### 9.1 Initial scope: run metadata and versioned content

Include `runs.metadata_json` from the first implementation, defaulting to an empty object. It holds validated, namespaced annotations such as notes, external tracking identifiers, and pack-specific descriptive attributes. Define registered namespace schemas and size limits in the common configuration/model layer so both backends validate identically. Metadata must not contain credentials, untracked artifact dependencies, authorization rules, or replacement values for canonical scientific fields.

Update annotations only through `update_run_metadata` with an idempotency key and expected run revision. Reject writes to deleting runs. Record the mutation in the durable backend transaction and operation receipt; increment the run revision without changing scientific config or replay hashes. Completed runs may receive annotations without rewriting execution evidence. Export/import preserves metadata. Metadata is researcher-facing by default, not automatically agent- or monitor-visible.

Keep core filters on typed columns. Registered metadata fields may opt into typed, allowlisted query operators with identical file/PostgreSQL semantics; unknown filters fail explicitly. Do not promise arbitrary JSON querying. Move frequently filtered attributes to typed columns or indexed projections when measured usage justifies it.

| New run content | Existing extension point |
| :--- | :--- |
| Scenario-specific events | Versioned event types and validated payload schemas. |
| Screenshots, audio, generated code, embeddings | Artifact kinds, media types, content schemas, and codecs; storing embeddings does not imply vector search support. |
| Additional evaluation criteria | Versioned metric definitions and results. |
| Provider-specific model details | A versioned model-call payload extension added through an explicit schema migration; promote common query fields to typed columns. |
| Additional snapshots, agent views, or recorded memory | State-record kinds and artifact codecs, with explicit dependencies. |
| New statistical comparisons | Versioned analysis method/result schemas with pinned input boundaries. |
| Larger trace payloads | Immutable artifact chunks and rebuildable indexes. |

These extension points avoid a new table for every output type. They do not remove the need for migrations when ownership, relationships, constraints, or query semantics change.

### 9.2 Deferred concerns and promotion criteria

The following are recorded for future design, not initial implementation requirements. Do not add placeholder tables, flags, or partial behavior for them now.

| Concern | When to revisit | Planned direction and constraints |
| :--- | :--- | :--- |
| Searchable tags | Researchers regularly filter/group by labels. | Add `run_tags` with a run FK and unique normalized tag identity through a migration. Preserve metadata annotations; define normalization and query parity before adding UI filters. |
| Execution retries and resume | The engine supports restarting or resuming a logical run. | Add `run_attempts` separating the logical run from infrastructure executions, attempt status, leases/fencing, and recorded boundaries. Preserve prior evidence; never overwrite failed execution history. Storage-operation retries and model-call attempts are not run attempts. Until then, an execution rerun gets a new run ID. |
| Multiple run inputs or parents | Workflows combine outputs from several runs. | Add a typed run-dependency relation, with cycle rules, provenance, and deletion protection. Keep checkpoint lineage as one parent per child; do not reinterpret it as an arbitrary workflow graph. Existing artifact dependencies remain required now. |
| Teams, projects, sharing, and tenancy | Deployment needs multiple users or isolated organizations. | Design explicit identity, ownership, membership, grants, and tenant-scoped constraints/deduplication. Existing access classifications remain necessary but are not a complete multi-user permission model. |
| Large-scale querying and event partitioning | Representative workloads exceed agreed latency/storage targets. | Benchmark first; add typed columns, targeted indexes, materialized projections, or partitions through migrations. Preserve stable pagination, FK/deletion invariants, and file-backend query semantics or explicit resource-limit errors. |

### 9.3 Schema evolution in both backends

The PostgreSQL setup and migration CLI live in [db/README.md](../../../db/README.md). They create the database on explicit request, bootstrap the schema/ledger, and apply the store-identity and domain-table migrations. The file backend implements its own durable journal and schema upgrades. Each SQL migration and its ledger entry commit together under a migration lock; status checks report already applied and pending versions.

Migration prefixes may be consolidated into one SQL baseline plus a catalog of replaced identities/checksums and original segment boundaries. Fresh databases execute each verified segment in its own transaction and then record baseline adoption; databases with a fully applied matching prefix adopt without reexecuting SQL. Partial histories resume only the remaining embedded segments; gapped histories fail. Preserve audit rows and nested replacement lineage for subsequent squashes. Remove superseded SQL from the active tree only after fresh-install/resume/adoption equivalence checks and runner compatibility checks; retain old releases in version control. Consolidating files must neither combine transaction boundaries nor silently discard data transformations or become an unverified schema-only snapshot.

Schema migration support is an initial requirement for **both** implementations. PostgreSQL migrations alter tables and constraints; file migrations transform logical records in a new verified snapshot/journal generation. Both record migration versions and checksums in their logical `schema_migrations` records.

Run migrations with exclusive maintenance access and a recoverable backup. Validate record counts, IDs, dependencies, metadata, and replay hashes before publishing the new schema version. File migration must retain the old generation until atomic publication succeeds; PostgreSQL migrations must document transaction boundaries and recovery for any nontransactional steps. Failed or interrupted migration must not expose mixed schemas. Readers reject unsupported versions, and export/import checks source/target compatibility. Never silently rewrite historical scientific payloads or hashes to fit a new format; preserve the original representation and use explicit versioned adapters when needed.

Acceptance fixtures must exercise at least one old-to-new schema migration in each backend, interrupted migration recovery, and cross-backend export/import after migration. New schema fields require equivalent defaults and validation in both backends.

### 9.4 Other extension rules

- Add backends by subclassing `StorageBackend` and passing the same contract suite. Keep unknown optional capabilities false. Do not load arbitrary class paths from user YAML.
- Version storage schemas, trace schemas, artifact encodings, and metric definitions independently. A reader rejects newer unsupported formats instead of guessing. Migrations run explicitly before serving traffic and keep a checksum history.
- Pack-specific payloads use namespaced, versioned JSON and artifact codecs; generic columns handle common UI filters. Market tables are not required in the core storage schema: trades/orders/account journals are typed events and derived exports.
- Shared immutable blobs allow deduplication now. New compression/encryption policies get new blob identities; never rewrite bytes beneath a committed hash.
- Additional object stores can use a private transport adapter inside a consistency-owning backend. Additional query engines build projections; PostgreSQL or the file journal remains authoritative.
- Future tenancy requires tenant-scoped keys, constraints, authorization, and deduplication boundaries throughout the schema. Do not claim multi-tenant isolation from an unvalidated JSON field.
- Future ingestion subscriptions can use persisted commit positions; a broker is unnecessary for v1. Future resumable execution needs engine-level fencing and recovery validation beyond storage replay.
- Keep observability backend-neutral: commit latency/errors, pending-job age, orphan counts, integrity failures, bytes, query latency, and backlog. Instrumentation must redact secrets and sensitive prompts.

## 10. Switching stores and portable exports

Changing backend configuration is cheap; moving data is an explicit operation. Export a consistent selected boundary through the source backend, including logical records, schema versions, dependency closure, checksums, provenance, and bytes. Include the familiar F6 run files as derived views; record incomplete exports explicitly.

Import through the destination backend using an idempotent operation. Preserve run/episode/artifact IDs and scientific hashes; remap physical blob locators. Validate schemas, hashes, lineage, dependencies, counts, and replay boundaries before publishing imported roots. Reject conflicting existing IDs unless their canonical content is identical. Hide staging records until a complete import is committed; large imports may stage in batches behind one publication boundary.

For cutover, quiesce source writes, finish a final export, verify the destination, then change YAML for both runner and UI. Keep source read-only until verification succeeds. Never dual-write authoritative journals. Rollback selects the source only if no destination-only writes would be lost; otherwise reconcile/export those writes first.

## 11. Implementation sequence and acceptance

1. Implement common schemas, including validated run metadata, ABC, configuration loader, factory, typed errors, and backend contract fixtures. Define version compatibility and migration contracts for both backends.
2. Implement the file journal, artifact lifecycle, recovery, logical-schema migrations, mandatory UI queries, and F6 recording adapter. Validate replay and publication ordering before adding remote dependencies.
3. Implement PostgreSQL migrations, metadata transactions, MinIO transport, upload intents, cleanup outbox, and reconciliation. Run the same contract fixtures against real test services.
4. Integrate UI/analysis only through the shared API; add export/import and cutover verification. Enable optional checkpoint/branch paths only when engine capabilities exist.

Required acceptance cases:

- Run annotations persist and round-trip across backends; stale revisions conflict, deleting runs reject updates, and annotation changes leave scientific config/replay hashes unchanged. Unknown metadata filters and invalid namespace payloads fail explicitly.
- Both backends migrate an older schema with equivalent defaults and preserve record identities, dependencies, and historical hashes; interrupted migration never exposes mixed versions.
- Selecting either backend changes no runner/UI caller code; file mode starts without remote credentials or dependencies. Secrets never appear in exports, logs, or stored configs.
- Identical fixtures produce equivalent query results, lineage, missingness, metrics, and canonical replay hashes across backends. Replay makes zero provider calls.
- Failure before durable commit never publishes candidate engine state. Lost responses return the existing receipt. Same idempotency key with different content fails.
- Inject crashes at every upload/publication/delete boundary, including late object arrival after lease expiry; restart completes or explicitly blocks work without lost cleanup intent.
- Every published artifact has verified bytes; every managed upload has a durable reservation. Missing/corrupt bytes are detected and surfaced.
- Deleting a run removes its owned rows/references and physically removes unshared bytes. Shared bytes survive until the last reference is removed. Parent/analysis dependencies block accidental destruction.
- Concurrent reference creation versus final deletion cannot yield a live reference to deleted bytes. Stale upload workers cannot publish into deleted runs.
- Versioned-bucket deletion removes actual versions and ambiguous-upload remnants; object lock/permission errors remain pending or blocked, never reported as successful deletion.
- Truncated local journal tails, interrupted compaction, open-file deletion failures, and multiple local writers recover without accepting a partial transaction.
- Paging under concurrent writes is stable; exact event drill-down survives downsampling; unsupported optional queries return typed capability errors.
- Authorization tests cover private prompts, researcher truth, cross-run artifact IDs, expired downloads, and path escape attempts.
- Export/import preserves all dependency closures and counts; restored backups pass reference-integrity and replay validation.

Before implementation acceptance, measure representative run/event/blob sizes and set query/commit latency targets. Those figures are not yet established in this repository and must not be invented. Pin and integration-test the chosen PostgreSQL/MinIO/client versions, filesystem durability mechanisms, and deployment backup policy.
