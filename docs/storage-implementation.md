# Storage implementation progress

The storage design's four phases are implemented in order, with two bug sweeps and a commit per phase. Existing migration tooling and specifications were uncommitted at the start; the phase-one commit includes that reviewed foundation.

## Phase 1 — Common contract

Implemented the inheritance boundary, portable typed records, typed errors, YAML configuration, lazy backend selection, and versioned model contract. Remote clients are optional dependencies (`uv sync --extra postgres`). The factory resolves concrete implementations delivered in phases 2 and 3.

- Sweep 1: checked missingness, query bounds, nonfinite JSON, and private-artifact ownership. Added validation tests.
- Sweep 2: checked imports, schema isolation, and model-call completeness/cost. File-mode imports do not load remote clients; successful calls require a recorded response, and known costs require finite values and currency.

The engine and UI have not been built in this repository. Phase 4 will provide tested adapters against the backend API; it will not invent a separate engine or frontend.

## Phase 2 — File backend

Implemented domain operations, checksummed transaction segments, durable snapshots/compaction, immutable shared blobs, intents, cleanup jobs, metadata/revision validation, core queries, checkpoint lineage, metrics, analysis provenance, and the recording adapter. Every published transaction is a separately flushed and atomically renamed `.txn` file; abandoned temporary files are not commits. Corrupt published files fail closed instead of guessing whether an acknowledged commit can be discarded.

- Sweep 1: exercised failed commits, upload retry, deletion retry, shared-byte retention, and incomplete writes. Candidate state is not published on recording failure.
- Sweep 2: found caller-modified deletion plans could evade dependency checks; deletion now recomputes the critical reference checks under the store lock. Added stale-plan, private-artifact, compaction-interruption, and idempotent-delete coverage.

The initial implementation serializes metadata mutations for correctness and scans bounded logical records. This deliberately favors a verifiable small-study store over throughput; query limits return explicit errors. It does not advertise arbitrary SQL/vector search or multi-host file access. Windows uses flushed files and `MoveFileExW` with write-through; deployment hardware still determines power-loss guarantees.
