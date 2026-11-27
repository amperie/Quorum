# Read-only explorer implementation

Scope: the agreed read-only explorer, recorded-evidence inspection and descriptive comparison. Follow `ui.md`; execution/forks, saved analyses, statistical estimators and lifecycle mutations remain deferred. PostgreSQL/MinIO is the development and acceptance backend; file parity remains required.

1. Shared bounded discovery/evidence queries and consistent read views; live database and file contract tests.
2. Backend-neutral explorer services and authenticated HTTP API with generated OpenAPI; access, precision, missingness and error tests.
3. Browser run explorer, experiment discovery, filters, metrics, artifacts and lineage; browser workflow tests.
4. Synchronized timeline/state/model evidence and descriptive comparison/first divergence; full integration and browser E2E on both stores.

Each phase gets two bug sweeps, fixes, relevant tests and a commit. Finish with two system sweeps, complete regression/E2E, documentation and push. No simulation source edits during replay acceptance.

Initial implementation choices: FastAPI with a small bundled browser client; server-side researcher credentials from `.env`, loopback hosting by default, no browser-selected access roles. Typed bounded evidence queries consolidate related S05–S10 operations rather than proliferating nearly identical methods. The first read view uses strict store revision consistency: any intervening mutation requires refresh, never silently mixing panel versions. This is conservative and does not promise append-tolerant MVCC snapshots or high-throughput querying.

## Phase 1

Implemented shared discovery, name search, joined run summaries, revision-bound pagination, read views, bounded evidence/lineage, definition lookup and bounded logical artifact reads. No schema migration is needed. Sweep 1 checked empty-result validation, stale cursors, scope/access and resource limits. Sweep 2 added rejection of forged event boundaries and unsupported timestamp filtering, and checked ancestor capture and fork cutoffs. Gates: 29 initial checks, then 28 final checks across live PostgreSQL/MinIO and files; each service run also passed 13 PostgreSQL migration tests. Lint and typing pass. Queries remain correctness-first bounded scans inside backend transactions.

## Phase 2

Added `ExplorerService`, authenticated FastAPI routes, typed query DTOs/OpenAPI, counter-safe wire serialization, bounded attachment downloads, safe errors and a YAML/.env composition root (`quorum serve`). Sweep 1 checked authentication, unknown fields, ownership, decimal-string counters and stale views. Sweep 2 fixed actual-body limits even with a false Content-Length, uniform HTTP errors and discovery revision races; added response-budget and write-route rejection checks. Final combined gate: 24 tests on PostgreSQL/MinIO and files plus 13 live migration tests. The supported HTTP test client replaces its deprecated predecessor; five local adapter checks passed after that dependency change. Lint and typing pass.

## Phase 3

Implemented a bundled responsive browser explorer with in-memory authentication, experiment navigation, global server-side filters, paginated run/evidence lists, metric definitions, safe downloads and lineage. Sweep 1 exercised actual-engine recordings through both HTTP servers, login, filtering, download, stale-view recovery and narrow screens (13 browser/HTTP checks passed). Sweep 2 tested rapid selection changes and hostile recorded names, fixed stale detail/pagination races and corrected long-name button wrapping and microsecond labels. All four expanded browser workflows passed on PostgreSQL/MinIO and files; each live harness also passed 13 migration tests. Desktop/mobile screenshots were visually inspected and retained under `data/ui-evidence`.
