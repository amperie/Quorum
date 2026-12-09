# Experiment-owned evidence

New physical evidence belongs to one experiment. Run objects use
`experiments/<experiment UUID>/runs/<run UUID>/`; experiment-level artifacts use
`experiments/<experiment UUID>/artifacts/`. Standalone analyses have their own
`analyses/<analysis UUID>/` namespace. Configured backend prefixes remain outside
these paths. File storage uses the same layout beneath its root.

Blobs are reused only within an owner folder. Codec record identities include the
experiment UUID, allowing sharing within an experiment without sharing records
between experiments. Imports normalize legacy shared records and bytes into these
namespaces before publishing. Logical artifact IDs, checksums, commit hashes and
recorded values remain unchanged. Cross-experiment artifact dependencies are
rejected; existing branches already require the same episode/experiment. Saved
analyses retain their explicit input dependency checks.

Migration 0009 adds indexed experiment ownership to SQL run records, blobs,
artifact storage metadata and codec records/reference links. SQL validates run
ownership and rejects cross-experiment codec references. Existing legacy nodes
remain readable; they must be backfilled before the full experiment fast path is
available. The migration changes no artifact bytes.

## Deletion

A full owned experiment is marked deleting in a short transaction. Its durable
operation then removes each run's SQL records, reference links, payloads and
artifacts in separate background transactions. Object jobs are fenced until the
SQL phase finishes. The UI displays database batch progress, object counts, then
folder cleanup; phases without a reliable total use an indeterminate indicator.

After tracked objects are removed, cleanup deletes any remaining objects and
versions under the exact experiment prefix, in batches of at most 1,000. This
also removes unpublished chunks left by interrupted writes. Prefix cleanup is
retryable and cannot touch a sibling experiment. Catalog roots disappear
permanently only after this finishes. Partial run/artifact deletion retains the
reference checks needed for shared data within an experiment. Legacy or
analysis-inclusive plans use the existing safe deletion path.

## Artifact compaction and model requests

Small run artifacts are packed using the existing bounded immutable chunk format
(default 8 MiB / 512 members). Individual artifacts still have independent IDs,
access checks, original checksums and exact-byte reads. Large artifacts remain
standalone. Both backends verify stored bytes before publishing references.

A new model request artifact is an exact byte window into the corresponding full
model response record. Its metadata records the source size/checksum and offset;
reads verify the source and then the original request checksum. This removes the
second stored request without changing response records, request IDs, replay or
UI downloads. New raw recovery logs record the view operation rather than a
second request body. Portable exports flatten views to ordinary logical bytes.
Imports automatically compact closed runs and restore matching request views.
Each run uses its own import lock, so unrelated result imports remain concurrent.
A retry resumes compaction after an interrupted import; publication preserves
the previous readable artifact references until replacement succeeds. Pending
cleanup of obsolete physical blobs does not prevent a logical export.

Backfill closed, ingested runs explicitly:

```bash
python -m quorum.storage.backfill data/deployment.yaml RUN_UUID [RUN_UUID ...]
```

Backfill publishes replacement chunks and scoped record nodes atomically per
run, preserves logical bytes and identities, and queues old unreferenced blobs
for background deletion. Interrupted publication leaves the old catalog intact.
Model request copies are folded into their matching response records when the
bytes match exactly. Original historical raw recovery logs are preserved byte
for byte, including their original checksums and any historical duplication.

Replay compatibility includes a narrowly pinned bridge for the previous recorder
implementation: all other execution fingerprints must still match. Changes to
either reviewed implementation disable the bridge; there is no general bypass
of replay provenance checks.

## Production reset

On 2026-12-08 the user explicitly authorized removal of every existing experiment.
The reset removed 20 experiments / 99 runs and 149,769 production object versions.
The database catalog and `quorum-results/v1/` prefix were verified empty. Test
schemas and their separate `tests/<UUID>/` prefixes were excluded. The earlier
long deletion had already stopped before this reset.

## Validation

Two bug sweeps covered ownership/deletion integrity and migration/import/replay
compatibility. Validation used disposable PostgreSQL/MinIO stores and the file
backend, including browser deletion, legacy-recorder replay, branch checkpoints,
failure recovery, and a 20,000-event deletion with writes between cleanup batches.
The broad end-to-end pass completed 77 tests; targeted migration/import/deletion
checks completed 63 tests plus 20 migration subtests. Additional import compaction
checks cover byte-for-byte reads, restored request views, retry and re-export.
The final import/ownership pass completed 42 tests; the closed-run concurrency
and engine lifecycle pass completed 20 tests, with both compaction interruption
recovery cases passing separately after correcting the failure injection.
Frontend build/type checks, Python lint/type checks and diff checks passed.
