# Storage implementation progress

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

The storage design's four phases are implemented in order, with two bug sweeps and a commit per phase. Existing migration tooling and specifications were uncommitted at the start; the phase-one commit includes that reviewed foundation.

## Phase 1 — Common contract

Implemented the inheritance boundary, portable typed records, typed errors, YAML configuration, lazy backend selection, and versioned model contract. Remote clients are optional dependencies (`uv sync --extra postgres`). The factory resolves concrete implementations delivered in phases 2 and 3.

- Sweep 1: checked missingness, query bounds, nonfinite JSON, and private-artifact ownership. Added validation tests.
- Sweep 2: checked imports, schema isolation, and model-call completeness/cost. File-mode imports do not load remote clients; successful calls require a recorded response, and known costs require finite values and currency.

Correction: the storage work began in a stale checkout. The existing engine, market pack, and E1 implementation were already built in another checkout and are now consolidated here. Phase 4 supplied storage adapters; integrating the existing engine with them is the next task.

## Phase 2 — File backend

Implemented domain operations, checksummed transaction segments, durable snapshots/compaction, immutable shared blobs, intents, cleanup jobs, metadata/revision validation, core queries, checkpoint lineage, metrics, analysis provenance, and the recording adapter. Every published transaction is a separately flushed and atomically renamed `.txn` file; abandoned temporary files are not commits. Corrupt published files fail closed instead of guessing whether an acknowledged commit can be discarded.

- Sweep 1: exercised failed commits, upload retry, deletion retry, shared-byte retention, and incomplete writes. Candidate state is not published on recording failure.
- Sweep 2: found caller-modified deletion plans could evade dependency checks; deletion now recomputes the critical reference checks under the store lock. Added stale-plan, private-artifact, compaction-interruption, and idempotent-delete coverage.

The initial implementation serializes metadata mutations for correctness and scans bounded logical records. This deliberately favors a verifiable small-study store over throughput; query limits return explicit errors. It does not advertise arbitrary SQL/vector search or multi-host file access. Windows uses flushed files and `MoveFileExW` with write-through; deployment hardware still determines power-loss guarantees.

## Phase 3 — PostgreSQL/MinIO

Implemented the relational schema, PostgreSQL metadata transactions, indexed run/event queries, private MinIO object transport, version-aware cleanup, and a database trigger that preserves cleanup intent for removed artifact references. Complete validated records live in JSONB; generated typed columns enforce/index the relationships and common query fields listed in the design. This representation avoids independently maintained copies of domain records. Other fields can be promoted to typed projections through later migrations.

The first implementation serializes metadata mutations with a store-level advisory lock. Blob network I/O uses separate per-blob session locks outside metadata transactions, so deletion and stale upload workers cannot cross. Multi-host correctness is supported; high-throughput concurrent writes and sharding are not claimed. Uploads use bounded single-object PUTs rather than multipart uploads, so no multipart cleanup protocol is needed for this version.

- Sweep 1: verified relational constraints, trigger schema resolution, shared references, verified publication, and physical removal of all MinIO versions.
- Sweep 2: checked indexed query parity, recorded source dependencies, retries after lost upload publication, concurrent callers, and deletion versus paused upload. Direct SQL and S3 clients remain inside the backend and administration/test tooling.

Test infrastructure uses disposable PostgreSQL 16 and pinned MinIO containers with generated `.env` secrets. The MinIO fixture is a [Coollabs build of the official source](https://github.com/coollabsio/minio), used only for testing because upstream image archives were unavailable. Local Docker credentials are not changed. WSL hosts need a foreground keepalive during Windows-side tests; the harness owns and closes it.

## Phase 4 — Consumers and portable transfer

Implemented backend-neutral results, maintenance, replay, and paired-analysis services, plus administrative CLI and portable export/import. Import stages verified objects using durable intents and publishes the validated graph atomically; identities and canonical hashes survive switching backends. Architecture tests prohibit persistence imports/private hooks in consumer layers. Checkpoint manifests register their dependencies explicitly. Operational setup, cutover, and limitations are in [storage usage](storage-usage.md).

- Sweep 1: exercised failed/partial imports, corrupted bytes, identity conflicts, origin reimports, and cross-backend round trips. Fixed the Windows export flush handle and verified that unsuccessful imports publish no runs.
- Sweep 2: checked canonical replay, event index integrity, deletion-protecting graph bindings, checkpoint manifests, configuration boundaries, and duplicate analysis pairs. Imports now reject omitted canonical bindings before publishing metadata.

Validation: live PostgreSQL/MinIO suite passed 78 tests and 20 subtests, plus 13 PostgreSQL migration integration tests. The final additional import-binding regression and adapter checks passed 9 tests (one remote-only test skipped in that targeted local run).

## Final system sweeps and end-to-end suites

After all four phase commits, two additional system sweeps covered the complete implementation:

- Sweep 1: reviewed transfer graphs, reference cleanup, comparison compatibility, and independent writers. Fixed unreferenced blob imports, duplicate dependency acceptance, and pooling reversed/incompatible comparison arms. Added a three-process file-lock regression and a complete batch lifecycle parametrized over file and PostgreSQL/MinIO stores.
- Sweep 2: reviewed migration boundaries, schema compatibility after startup, mutated input models, and test-service teardown. Older file schemas now reject ordinary writes until upgraded; remote reads/writes reject changed logical schemas. Models are revalidated at the boundary, including aliased fields. Failed connection setup closes its connection, and fixture teardown attempts every owned container even if one stop fails. Versioned cleanup tests include historical PUT versions and a delete marker.

The batch suites record six completed runs across two episodes and three paired continuations, plus an incomplete checkpoint branch. They verify equal episode weighting, recorded-response replay without provider calls, UI queries/downloads, state/metric provenance, atomic transfer, dependency-protected deletion, cleanup completion, and idempotent delete retries. Shared contract tests and backend-specific failure tests cover additional races and interrupted publication.

Final acceptance on November 26, 2026: `uv run --extra postgres python -m tests.run_services --config data/services.yaml -q` passed **88 tests and 20 subtests**, with **13 additional real PostgreSQL migration integration tests** passing before pytest. Both end-to-end backend cases ran; none were skipped in this gate. The strengthened consumer-layer architecture check also passed separately. `python -m db.migrate validate` validated both checked-in migrations. Disposable service containers were stopped successfully.

Remaining integration/deployment work is explicit in [usage and scope](storage-usage.md): existing engine/frontend integration, engine leases and restoration, representative workload measurements, and production backup/security provisioning. The storage foundation is implemented; this is not a claim of production-scale performance certification.
