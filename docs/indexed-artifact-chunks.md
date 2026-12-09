# Indexed artifact chunks

New run ingestion packs small artifacts into bounded immutable objects. Model
requests and responses keep their individual artifact IDs, logical names, access
rules, dependencies, exact bytes, and SHA-256 checksums. Scenario packs and replay
code continue to use the same artifact API.

PostgreSQL remains the catalog. Each packed artifact adds a `storage_slice` with
its byte offset, stored length, compression encoding, and stored-byte checksum.
Many artifacts reference one blob row. MinIO serves a bounded HTTP range for an
individual artifact; the file backend uses a bounded file read. Both verify the
stored member checksum and the decompressed logical checksum. A request for a
public member does not return the other members in its object.

## Defaults

Under `storage.artifacts`:

```yaml
chunk_enabled: true
chunk_target_bytes: 8388608
chunk_member_bytes: 1048576
chunk_max_artifacts: 512
```

The entire object, including its index, must fit the 8 MiB bound. A chunk holds
at most 512 artifacts. Artifacts larger than 1 MiB, or members that cannot fit,
use standalone objects. Each member is compressed independently when useful.
The recovery log continues to use its existing streaming format and retains all
evidence. Packing reduces object count; it does not remove that recovery copy.
The UI's artifact count still counts logical evidence records, not MinIO objects.

These settings affect run ingestion, including recovery of pending recordings.
Ordinary direct artifact uploads and portable bundle imports still support the
standalone representation. Set `chunk_enabled: false` to disable new packing;
existing chunks remain readable.

## Publication and recovery

Chunks are uploaded and verified before the ingestion transaction commits.
Failure leaves no partially published catalog, and the local raw recording is
retained. Object keys include the run ID and complete chunk checksum, allowing
retries with the same evidence and settings to reuse uploaded bytes. The raw
recording is removed locally only after successful catalog publication.

Each object starts with `quorum.artifact-chunk.v1\n`, followed by independently
encoded members, a canonical JSON index, an eight-byte big-endian index length,
and `QCHUNK1\n`. The index records each original member's artifact ID, logical
size/checksum, and storage slice. PostgreSQL is the authoritative live index;
the embedded index also makes the immutable object inspectable on its own.

Deletion remains reference-based: removing one artifact does not delete the
chunk while another artifact still references it. Once all references are
removed, the existing asynchronous cleanup deletes the object and its versions.

## Compatibility

- Existing runs and standalone objects are unchanged and remain readable.
- Legacy and packed runs can coexist, replay, branch, and be inspected together,
  subject to the existing execution-version compatibility checks.
- Exports flatten members into the existing portable v1 bundle format. Artifact
  identities and evidence remain unchanged, so the archive does not require
  chunk-aware readers. Reimport into a chunk-aware store reuses matching existing
  chunk references rather than uploading unused copies.
- No SQL migration is needed: the index uses the existing JSONB artifact/blob
  records and their reference indexes. Update readers and writers before enabling
  packing across multiple hosts. Older software cannot directly read new chunks.
- Existing objects can be repacked with the explicit per-run backfill command in
  [experiment-owned storage](experiment-owned-storage.md). Logical bytes remain unchanged.

## Validation

The isolated file and PostgreSQL/MinIO scale test stores 1,000 small artifacts in
two chunks plus one recovery object. Tests cover exact range reads and index
bounds, empty and oversized members, corruption, access separation, partial and
full deletion, interrupted publication and retry, mixed-format replay without
provider calls, portable export/import, and reimport without blob growth.
Browser tests cover evidence downloads, synchronized inspection/comparison,
and deletion. Checkpoint branching and storage-contract regressions are included.

Experiment ownership, exact model-request views, and background prefix cleanup are
described in [experiment-owned storage](experiment-owned-storage.md).
