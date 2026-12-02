# Deletion and chart investigation — December 1, 2026

The live store was inspected read-only. It had 43 runs and 54,317 artifacts;
53,524 artifacts were model request/response records. No deletion operation had
been committed. The original server exception was unavailable, so its exact
cause could not be established from the generic UI message alone.

## Deletion

- Preserve safe storage exception messages in HTTP errors and log their causes.
  Resolve exception subclasses correctly: dependency conflicts are HTTP 409.
- Distinguish dependency blockers from an expired confirmation, and let the
  dialog refresh its preview after failure.
- Batch blob-reference checks and cleanup-job identity reads; use sets for bulk
  membership checks instead of repeatedly scanning artifact lists.
- Migration `0006_cleanup_blob_lookup` indexes the pending-job lookup used by
  PostgreSQL's artifact-deletion trigger. Without it, bulk deletion repeatedly
  scans the job table. Existing dependency checks and transactional deletion
  remain in place; MinIO cleanup still runs asynchronously.

Deploy the code, apply migrations using the deployment setup, and restart the
explorer. This investigation did not apply migrations to or delete live data.

## Charts and overview

Some live final snapshots exceed 35 MB, while general explorer artifact reads
are limited to 8 MB. Internal chart extraction now has a separate configurable
64 MB bound (`storage.query.max_series_source_bytes`). It caches compact
pack-defined series, not full snapshots. Raw downloads and HTTP responses keep
their existing bounds; chart definitions and interpretation remain pack-owned.

Overview reads use larger bounded pages and an internal shared decoded graph,
avoiding expansion of repeated observation structures solely for summaries.
Ordinary evidence reads still return independent, editable copies.

Read-only checks against a 5,045-event live run measured approximately 26.6 s
before, 8.0 s cold after, and 0.5 s cached. A 35 MB snapshot produced a 100-point
ACME price chart; repeat retrieval took approximately 0.45 s. Cold reads of
legacy runs without a persisted explorer projection are still slower than
cached reads. These are diagnostic timings, not controlled load benchmarks.

## Validation

Tests cover safe error messages, dependency preservation, expired previews,
failed-delete retry, asynchronous cleanup, browser deletion on both backends,
bulk catalog deletion with 2,001 artifacts, the new index, separate chart source
bounds, cache reuse, chart dropdown switching, and unchanged evidence decoding.
PostgreSQL/MinIO tests use isolated schemas and object prefixes.

## Model evidence storage

PostgreSQL stores model-call identities, agent/round links, status, token counts,
and request/response artifact references. Full payload bytes are immutable MinIO
objects. The raw recording also contains the uploaded payloads for recovery.

A future storage change can retain these logical records while packing payloads
into immutable bounded chunks, with PostgreSQL indexing object key, offset,
length, and checksum. Independently compressed records or blocks permit range
reads. One unbounded compressed file per run would complicate random access,
recovery, and live publication. Chunk packing is a separate storage-format and
replay compatibility change; this fix does not rewrite existing evidence.
