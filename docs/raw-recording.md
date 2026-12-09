# Raw recording and deferred file ingestion

## Agent runtime evidence

New framework runtime requests preserve separate system instructions, agent input,
and user/assistant history. `core.tool_call` and `core.agent_turn` are ordinary
registered events in the committed decision, using existing storage/artifact
formats. Tool results are intermediate evidence; proposals execute separately.
Tool outcomes become durable with the decision commit, whereas model attempts
retain their existing recording path.

File replay, storage replay, checkpoint creation/restoration, and branch replay
load recorded tool outcomes without invoking handlers. Missing tool evidence or
changed arguments fail replay. Source/runtime compatibility is still required.
Existing recordings are not enriched when the application is upgraded. See
[the runtime recording contract](agent-runtime.md#evidence-and-replay).

## Decision

The original diagnosis found whole-table work in both backends. The implemented
repair keeps file storage, separates raw recording from query publication, and
uses lazy row loading/delta writes in PostgreSQL. Subsequent UI work also moved
evidence filtering and paging into SQL; see [UI performance review](ui-design-review.md).
The measurements and gate results below describe their stated revisions.

`StorageBackend.recording_session(run_id)` is the backend-neutral boundary.
Both implementations return a single-writer recorder. Services never access
storage paths. PostgreSQL-backed runs spool under `storage.recording.root`,
namespaced by store UUID; file-backed runs spool under their store's `raw/`.

## Recording

An active file-backed engine run writes only `raw/<run-id>.jsonl`. Each frame
contains a versioned header, a recording operation, or a seal, with a checksum
and previous-frame hash. Each append is flushed and fsynced before acknowledgment.
One per-run ownership lock is held for the session. Different runs can record
independently. There are no catalog reads, global locks, journal scans, query
indexes, or snapshot compactions on this path after startup.

The stream contains initial state and manifest, commits/events, model requests
and responses, and final result artifacts and manifest. Bookkeeping is limited
to the current run's identities, commit position, and idempotency receipts.
No query-table copies are maintained while recording.

The catalog entry has `recording_pending: true` and remains queued until ingestion.
This persistent marker also prevents a second host from starting another writer
for the same run. The UI deliberately does not
show live event/model evidence. Here, queued means not yet published for queries;
it is not proof that no simulation process is running. Live progress is not part
of this change.

## Ingestion and consumption

After the writer closes, ingestion verifies the stream and applies its operations
through the same domain validation used by the public storage API. It builds the
existing query tables in one isolated catalog transaction, using in-memory
operation and event-position indexes. Readers observe either the prior catalog
or the ingested catalog, never a partial batch. Blob bytes are durably published
before their catalog references. PostgreSQL readers use the last committed catalog
while ingestion is in progress. The file backend still serializes catalog reads
and publication; an entire running simulation does not hold its catalog lock.

The file query representation remains the compatible `snapshot.json`, table-change
journal, and immutable artifact files. This change does not introduce a second
database format or claim indexed SQL-like performance for all file queries.
PostgreSQL query transactions now load rows lazily and flush only changed rows.
Mutation-idempotency and commit-boundary lookup use existing indexed generated columns.
Read-only, repeatable-read transactions keep metadata and lazily fetched rows in
one consistent PostgreSQL snapshot without waiting for ingestion. Writers still
serialize catalog changes with an exclusive advisory lock. An existing pinned
view is rejected after publication changes the store revision; refresh to see
the new catalog.
Operations that explicitly scan a logical table can still load that table, but
opening a transaction no longer loads and deep-copies every table in the store.
No database migration or new dependency is required.

Existing read views, permissions, pagination, transfers, and deletion use those
derived records. Query maintenance happens outside the recording hot path.

The exact original stream is retained as the researcher-only managed artifact
`recording.raw.jsonl`. The staging copy is removed only after its artifact and
derived records are committed. Transfers include the raw artifact; run deletion
cleans it up through the usual blob-reference lifecycle. Pending recordings block
run deletion until ingested or recovered.

## Failure and recovery

A failed append poisons that writer; it cannot acknowledge another operation.
Normal failed simulation results are ingested automatically; success is not a
prerequisite. An uncaught execution/final-artifact exception leaves a pending raw
file for explicit recovery, rather than publishing a misleading completed run.
An interrupted process releases its per-run lock. Existing raw paths are never
overwritten. Ingestion refuses an unsealed stream by default. Explicit recovery
accepts only complete checksummed frames before a torn final line, retains the
original bytes including that tail, and marks the run incomplete. Corruption of
a complete frame or data after a seal is an error, not a recoverable truncation.

```powershell
uv run quorum store ingest --run <run-uuid> --storage-config config.yaml --recover
```

Remote recovery needs the original spool file on the recording host (or a restored
copy at the configured store/run path); partial raw evidence is not yet in MinIO.
After ingestion, the raw artifact is retained in MinIO alongside the other artifacts.

Recovery is evidence ingestion, not resuming simulation or claiming successful
validation. An ingestion error leaves the raw staging file and the old catalog
intact. Retrying uses stable operation keys and reuses already published blob
bytes. A crash can leave unpublished blob files until recovery succeeds; do not
remove pending raw files manually. Completed ingestion can be retried safely.

## Phases and verification

1. Raw writer and framing: focused tests passed; sweep added duplicate artifact
   names/model identities, event references, poisoned-write handling, and rejection
   of post-seal data.
2. Deferred ingestion and lifecycle: 23 focused tests passed, including replay,
   rollback, recovery, raw retention/deletion and catalog visibility. Sweep added
   run-scoped ingestion, deletion/startup coordination and retryable publication.
3. Integration: final artifacts now enter the raw stream; tests cover process
   termination and simultaneous independent recordings. Sixteen focused file
   tests passed after the shared session refactor.
4. PostgreSQL follow-up: lazy row loading, delta writes and shared recording;
   38 focused tests and 13 live migration checks passed. Sweep covered persistent
   writer exclusion across hosts, mutation/deletion fencing, rollback, raw transfer,
   idempotent publication and single-row reads without whole-store loading.

The first broad run was invalidated by concurrent information-space source edits
(exact replay correctly rejected changed fingerprints) and stopped when the user
expanded the scope to PostgreSQL. It is not counted as full acceptance. A fresh
full-suite run uses a coordinated stable-source window; results follow below.

### Measured recording path

The stable-source full-window Bedrock-routing test uses a mocked provider and
50 decisions / 704 commits. Execution took 73.60 seconds: 63.79 seconds in the
simulation stage, with 3.54 seconds total in commit appends. Recording-session
setup/closing/ingestion took 5.04 seconds, outside the simulation stage. All
storage API time across execution was 12.98 seconds. These are stage measurements,
not additive independent figures (simulation includes its append time), and do
not include the later replay or represent live provider latency. Exact replay
passed for this test. Most remaining execution time is outside storage.

### Final combined validation (2026-11-27)

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml --basetemp=data/test-storage-final --junitxml=data/storage-final-tests.xml --durations=12 -q
```

The full suite completed with 768 passed, 20 subtests passed and one browser-test
failure in 3055.84 seconds; all 13 database migration checks passed. Both complete
paired E1 tests passed: 15 scripted/fake runs and their exact replays, plus the
separate full-window Bedrock-routing and recovered-retry tests. Providers were
mocked/fake; this is not a paid live-model acceptance result.

The browser test mutated the catalog after the detail panel appeared but before
its inspection requests finished. A legitimate stale-view response hid the panel
before the attempted download. The test now awaits the complete `openRun` promise
before intentionally invalidating its view. No runtime change was required.

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/test_explorer_browser.py tests/core/test_space_storage.py --basetemp=data/test-storage-browser-final --junitxml=data/storage-browser-final-tests.xml -q
```

The follow-up passed all 10 tests in 121.21 seconds and all 13 migration checks.
It reran the entire browser suite on both stores and added populated information-
space snapshot/projection recording and exact commit replay on both stores. Those
two new tests were added after collection of the full suite. The full suite was
not repeated after the test-only synchronization correction.

Source fingerprint remained
`189b0357063968bc9e7a1ecda1524f2ab75d13b49e0246713f80cc08242fb72d`
through both runs. Strict typing passed for all 95 source files; scoped storage
lint and whitespace checks passed. Repository-wide lint retains 30 preexisting
findings (27 within `src`/`tests`); no blanket lint-clean claim is made. Disposable
service containers were cleaned up by both harness runs. XML evidence remains
under the Git-ignored `data/` paths above.
