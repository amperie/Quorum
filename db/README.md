# Database migrations

Information-space descriptions and advertised claims live in recorded scenario
configuration. Agent model messages and tool/turn outcomes use existing model
artifacts and event records; the agent-runtime feature adds no database migration.
See [recording](../docs/raw-recording.md) and [runtime evidence](../docs/agent-runtime.md#evidence-and-replay).
The migration commands below still apply to storage schema changes.

The initial migrations create the store metadata and complete run-storage tables,
constraints and indexes. The storage model defaults to files; Linux setup configures PostgreSQL/MinIO and
commands prefer its `data/deployment.yaml` when present. Database
administration uses a separate migration role and explicitly invoked CLI;
application startup does not migrate automatically. For a native Linux server,
[the setup script](../docs/linux-setup.md) provisions the database, runs migrations
and starts Quorum against existing PostgreSQL and MinIO services.

For an existing setup-managed Linux deployment, run `bash setup.sh --migrate-only`.
It stops the UI, reads migration credentials from the repository `.env`, applies
pending migrations and runtime grants, then restarts the service after health
checks. The generated `data/deployment.yaml` points to `data/runtime.env`, which
deliberately excludes migration credentials; do not use that runtime file as an
administration credential source. Critical analysis requires migration
`0010_critical_analysis`; see [critical analysis and archives](../docs/critical-analysis.md).

## Initial setup

From the repository root:

```powershell
uv sync --extra postgres
Copy-Item .env.example .env
# Fill in .env credentials and configure the PostgreSQL connection in config.yaml.
uv run --extra postgres python -m db.migrate validate
uv run --extra postgres python -m db.migrate init-db
uv run --extra postgres python -m db.migrate apply
uv run --extra postgres python -m db.migrate status
```

The example YAML requires TLS and a CA certificate. For a deliberate local-only development server, set `sslmode: disable` and remove `sslrootcert`. All settings and timeout values belong in YAML. The CLI reads credential values only from the configured `.env` file, without shell-variable overrides or dotenv interpolation. Never commit that file.

## Reset experiment data

For a clean PostgreSQL/MinIO experiment store, preview the reset from the repository root:

```powershell
uv run --extra postgres python scripts/reset_store.py --config data/deployment.yaml
```

The preview prints the target database, schema, store UUID, row counts and MinIO object counts. Stop the UI, simulation workers and other storage writers, then apply using the exact UUID from the preview:

```powershell
uv run --extra postgres python scripts/reset_store.py --config data/deployment.yaml --apply --confirm-store "PASTE_STORE_UUID_FROM_PREVIEW" --writers-stopped
```

This clears all Quorum storage tables and objects beneath the configured MinIO prefix while preserving the schema, migration history, store UUID and bucket. Add `--whole-bucket` only when every object in the bucket should be erased, including objects outside the configured prefix. The script does not delete local recording spool files. The reset is irreversible; take a backup first if the data might be needed.

`init-db` creates the configured database through the maintenance database. It requires an existing role with CREATEDB permission; managed deployments can provision the database externally and skip this command. It never drops or replaces a database. Database creation is separate because PostgreSQL does not allow it inside a transaction ([PostgreSQL documentation](https://www.postgresql.org/docs/current/sql-createdatabase.html)). Provision production roles/grants externally; do not give runtime services the migration credentials.

`apply` creates the dedicated schema and bootstrap migration ledger, then executes
`0001_initial_store.sql` for store identity/version and `0002_storage_records.sql`
for the domain tables and indexes. The schema's owner must be the migration role;
do not grant schema CREATE or ledger writes to application roles.

## Applied migration tracking

`<configured_schema>.schema_migrations` contains:

| Column | Meaning |
| :--- | :--- |
| `position` | Monotonic database-generated receipt order; used to detect reordered applied SQL. Baseline adoption can occur later than its original SQL. |
| `version` | Unique migration ID from the ordered catalog. |
| `checksum` | SHA-256 of UTF-8 SQL with normalized line endings. |
| `applied_at`, `applied_by` | When and which database role recorded it. |
| `mode` | `executed` SQL or `adopted` equivalent baseline. |
| `replaces` | Historical identities/checksums covered by a squashed migration. |

The bootstrap ledger is runner-owned infrastructure, created transactionally before ordinary migrations; it cannot record its own creation. Store identity and application schema setup are the first tracked SQL migration. Future changes to the ledger require an explicit runner compatibility upgrade. A development ledger created before the `position` field was introduced requires a reviewed upgrade that preserves historical execution order; never clear a populated ledger to bypass validation.

The runner holds a PostgreSQL advisory lock for the schema and executes each SQL migration and its ledger insertion in one transaction. A failure rolls back that migration; earlier successful migrations remain applied. Rerunning continues from that boundary. A status check does not create tables. Unknown migrations, changed checksums, and gaps in applied history fail closed. Applied SQL is immutable: make a new migration to correct it.

## Adding migrations

Add an ordered SQL file such as `0003_extension.sql` and append its ID/file to `db/migrations/catalog.yaml`. Catalog order is authoritative. Use unqualified application table names; the runner quotes and sets the configured schema search path. Set `store_metadata.schema_version` explicitly when the logical record format changes; SQL migration count is not that version.

Scripts are trusted, reviewed repository code. They must contain only transactional PostgreSQL SQL, without transaction-control statements, session-setting changes, ledger writes, or external side effects. A tokenizer rejects direct transaction/session commands while allowing procedural function bodies and string literals; it is not a security boundary against malicious SQL. Nontransactional operations such as concurrent index creation are not supported yet. Do not add live network lookups, application callbacks, or runtime credentials to scripts. There is no automatic downgrade; use reviewed forward repairs or a verified backup restore.

Configuration validation rejects duplicate YAML keys, unknown migration/connection fields, invalid ports/timeouts, and database/schema names outside lowercase identifiers of 1–63 characters. This also prevents PostgreSQL identifier truncation from making two schema names share storage but use different migration locks. Paths resolve relative to the YAML file. YAML parser failures do not echo source lines that might contain secrets.

## Squashing a migration prefix

For example, after migrations through `0012_results`:

```powershell
uv run --extra postgres python -m db.migrate squash --through 0012_results --id 0012_baseline --output db/migrations-next
```

This generates one SQL file containing the selected prefix in order, a catalog with replacement IDs/checksums and segment boundaries, and copies of any later migrations. Each original SQL segment is verified and executed in its own transaction. The runner never sends the entire baseline as one SQL batch. Do not execute a generated baseline directly through psql. It does not contact a database, overwrite the source, or delete old files. Set `storage.migrations.directory: ./db/migrations-next` to use the generated bundle for validation. `--output` is an explicit local artifact destination, not a deployment setting.

- **Fresh database:** executes and records each original segment, records baseline adoption, then executes later migrations.
- **Database with the complete old prefix:** verifies historical checksums, records baseline adoption, and does not execute its SQL again. Old ledger rows remain as audit history.
- **Database partway through the prefix:** verifies the completed prefix and executes only remaining embedded segments before adopting the baseline. Gapped or changed history is rejected. An interrupted baseline resumes the same way; never fake applied versions.
- **Already baselined database:** skips the baseline after checksum verification.
- **Repeated squash:** carries nested replacement identities, so databases installed through earlier baselines or original migrations remain recognizable.

This is file consolidation, not SQL optimization: historical CREATE/ALTER/data transformations remain in the one file. It avoids inventing a schema snapshot that loses data migrations. Catalog replacement metadata and ledger receipts necessarily grow as history grows, even though executable files can collapse into one. Preserving transaction boundaries matters: PostgreSQL requires an added enum value to commit before later SQL can use it ([ALTER TYPE documentation](https://www.postgresql.org/docs/current/sql-altertype.html)). Missing trailing semicolons and function bodies also retain their original execution boundaries. Repeated squashes preserve original segments rather than executing older baselines as single transactions.

Before retiring the original catalog, test fresh installation, partial resume, and adoption against representative populated databases, verify schema/data equivalence, and deploy a runner that understands segments to every affected deployment. Then replace the active catalog directory with the verified bundle in a reviewed repository change; remove superseded SQL files from the active tree and retain the old release in Git. Do not remove original files while an older runner still needs them. Back up before any production migration or cutover. Squashing never erases database audit rows.

## Validation

```powershell
uv run --extra postgres python -m unittest discover -s tests -v
uv run --extra postgres python -m db.migrate validate
```

Unit tests cover history/checksum validation, partial/gapped histories, repeated squash paths, source preservation, SQL command guards, configuration validation, and path containment. A separate integration suite exercises real PostgreSQL. Point it only at a disposable test server with a dedicated YAML configuration and `.env` credentials:

```powershell
uv run --extra postgres python -m tests.postgres_integration --config data/migration-tests/config.yaml -v
```

The suite creates the configured test database if needed, uses uniquely named test schemas, and removes those schemas afterward. It tests rollback, concurrent runners, lock timeout, setup/idempotency, transaction-sensitive enum migrations, interrupted baseline resume, and adoption without repeated data writes. It is deliberately excluded from ordinary unit-test discovery. PostgreSQL 16 was exercised in the bug sweep; other server versions still need deployment validation. The file backend has a separate versioned journal upgrade path, tested in the storage suite; it does not execute SQL migrations.


Migration `0008_record_gc_queue` adds durable, bounded shared-record reclamation.
Deploy it with the matching Python change and runtime grants; see
[deletion locking and upgrade instructions](../docs/storage-locking.md).
