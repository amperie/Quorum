# Efficiency diagnostics implementation

Researcher-only diagnostics explain portfolio allocation gains without changing
agent observations or trading decisions. Versioned artifacts are calculated once
before recording ingestion; the UI reads summaries and bounded evidence pages.
Old recordings require an explicit offline backfill, never a page-load replay.

## Contract and phase gates

1. Definitions/performance baseline. Review accounting and information provenance separately.
2. Preprocessing. Review deterministic/resumable publication and bounded memory/storage separately.
3. Decision evidence. Review visibility/resources and counterfactual limitations separately.
4. API. Review permissions/boundaries and bounded request costs separately.
5. Run UI. Review reconciliation/navigation and rendering/accessibility separately.
6. Experiment UI. Review aggregation/coverage and large comparisons separately.
7. End-to-end/backfill. Review recorded evidence and performance regressions separately.
8. Browser evaluation. Fix layout/interaction defects, then review affected regressions.

Each phase requires both sweeps before completion. Evidence and results are recorded below.

## Definitions

Available gains = optimal inventory utility minus period-start utility. Realized
gains = end-of-period utility minus period-start utility. Remaining gains =
available minus realized. Periods close before valuation changes. Cash transfers
cancel across agents. Ratios with zero opportunity are undefined. Aggregate
efficiency divides sums, not an average of percentages. Negative gains are retained.
Optimal holdings are one of potentially several equally optimal allocations.

Visible profitable offers are decision-time indicators using only the recorded
prompt's delivered quotes and own account/preferences. They are not guaranteed
executions or additive lost surplus. Quotes can race or become stale. Own resting
quotes must be subtracted from visible depth. Financing, position caps, lot grids
and outstanding commitments constrain feasible quantities. Unsupported evidence
is unavailable, not a zero. Model explanations are reported statements, not causes.

Researcher allocation gaps do not establish what an agent knew. News delivery
time, first decision observing news, subsequent actions and trades are distinct;
temporal association does not establish causation. Recovery is first observed
90% opportunity capture within a valuation period, censored at the next change.

## Performance budgets

No raw event/model scans on diagnostic read requests. Evidence pages contain at
most 50 rows, returned summaries at most 100 cells per request. Experiment reads
process at most 20 run summaries per page, with explicit coverage and pagination.
Use immutable artifact identities, recorded commit boundaries, and bounded caching.
Never silently truncate accounting. CPU-intensive backfills are explicit offline
operations and must not modify scientific evidence or trigger provider calls.

## Validation log

Phase 1 sweeps: reviewed current utility/optimizer/period implementation and prompt
visibility. Found that shared opportunities cannot be added as losses and own
quotes must be removed from public depth. Defined both as required invariants.
Existing concurrent chart changes are excluded from this implementation's scope.

Phase 1 baseline: existing two-run stored metric test took 17.10 seconds (file
backend). Initial invocation could not create the default temporary directory;
validation uses explicit workspace-local temporary directories.

Phase 2 sweeps: deterministic output and period reconciliation passed, including
undefined zero-opportunity ratios. Resume/backfill tests passed without live model
calls. Optimizer calls were moved out of the per-execution loop; only period
boundaries require optimization. Storage uses existing packed immutable artifacts.

Phase 3 sweeps: own quotes are excluded; other agents' private schedules ignored;
cash constraints distinguished from offers not taken. Failed model calls are
separate from deliberate inaction; crossing replacements count as attempted
opportunities. News records retain source space, economic time, delivered time,
first observation and subsequent order/execution delays (censored at period end).
Harmful executions use researcher valuations, explicitly distinguished from the
agent's knowledge. Opportunities are conservative one-lot indicators.

Phase 4 sweeps: summary/evidence reads query only named artifacts; commit boundary
checks reject stale materializations. Tests exercise source downloads and invalid
cell filters. Reads cap evidence at 50 rows and holdings/cells at 100. PostgreSQL
artifact-name filtering now uses its existing generated column/unique index.
Two-run recording measured 15.98–16.57 seconds with diagnostics; small summary
read measured 35–45 ms and 1,566 JSON bytes. These are local file-backend figures,
not production PostgreSQL latency claims.

Phase 5 sweeps: checked stock/period filters, zero/negative-value labels, counting
units, and evidence provenance. Browser evaluation found ambiguous accessible
names on wrapped selects; explicit labels added. Components abort superseded
requests and mount lazily; long tables use bounded pagination.

Phase 6 sweeps: aggregate cells sum gains/opportunities rather than percentages;
model comparisons are labelled observational. Pages show availability and run
status, and explicitly scope aggregates to up to 20 runs. More than 100 group
cells are explicitly marked, not silently omitted. No raw event reads are used.

Phase 7 sweeps: ingestion/read/backfill tests passed with exact 81.25% fixture
reconciliation and original source-artifact downloads. Reprocessing preserves
scientific records. PostgreSQL query construction uses the generated logical-name
column (unit-tested); existing file-backend read/permission/boundary tests passed.
Production PostgreSQL/MinIO performance was not measured in this local evaluation.
The 10-agent/100-round fixture generated 1,000 fake-model decisions. Diagnostic
preprocessing measured 0.129 seconds, a 16,161-byte summary and 580,720 bytes of
artifacts. Simulation is excluded from that timing (the full fixture took 154 s).
Later news delivery provenance adds small projection records; this measurement
is the conservative initial diagnostic payload, not a full production trace.
The initial scale fixture omitted required token usage, triggering simulated
provider errors/retry waits; it was stopped and corrected before measurement.

Phase 8 sweeps: browser evaluation found/fixed ambiguous filter labels, cramped
summary figures, overview filters appearing below diagnostics, excessive decimal
places, narrow run-name columns, and diagnostic tabs lost on refresh. Desktop and
390px layouts have no document overflow. Pagination keeps wide tables within
scrollable containers. Source observation/response and exchange-event downloads,
experiment comparisons and persistent navigation pass the browser workflow.
Final review also fixed retry-correction text preventing prompt-context parsing.

## Operation and limits

New root portfolio runs produce these diagnostics before ingestion automatically.
Open **Diagnostics** within a run, or **Show experiment diagnostics** in experiment
Results. Select a stock/period to inspect its allocation and evidence. Experiment
cells expose contributing runs and their first-passage recovery times.

Older completed root runs can be backfilled explicitly, without provider calls:

```powershell
uv run python -m quorum.services.backfill_diagnostics data/deployment.yaml RUN_UUID
```

Run this on the machine owning that storage configuration. The command publishes
derived pages first and the manifest last; retrying resumes incomplete publication.
It does not modify the recorded prompts, decisions, results or scientific manifest.
Branch backfills are rejected until inherited source identifiers are supported.
Non-portfolio markets have no portfolio diagnostic report. Active runs show a
processing state, rather than recomputing diagnostics during browsing.

Evidence page limits: 50 rows; holdings/heatmap limits: 100 rows; experiment page:
20 runs. Experiment statistics describe the displayed page, not unseen runs.
Summary JSON has a 2 MiB read ceiling and an immutable-content cache bounded to
16 entries. Full evidence is downloaded only on request. Initial summaries include
compact agent counts, not prompts. Missing observations and unsupported prompt
versions are counted explicitly. Original model artifacts and exchange events
remain the audit source. Recovery is first passage, not sustained convergence.
