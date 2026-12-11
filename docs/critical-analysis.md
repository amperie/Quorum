# Critical analysis and archives

Quorum separates data retention from query materialization. Full evidence is
retained. A run can be ready for charts and inspection while its journal and
snapshots remain in a verified archive.

## Configuration

Deployment default in the storage configuration:

```yaml
storage:
  recording:
    root: ./data/recordings
    publication:
      retention: full
      materialization: critical
```

An experiment can override the publication policy without changing scientific
inputs, agent observations, prompts, or the simulation fingerprint:

```yaml
execution:
  backend: ray
  max_parallel_runs: 16
  max_parallel_imports: 3
  publication:
    retention: full
    materialization: critical
```

Use `materialization: full` when immediate raw-history queries or replay are
required. This does not disable the critical projections. Discarding archive
evidence is deliberately not a supported retention mode.

Ray workers keep completed local bundles for recovery. PostgreSQL-backed serial
execution with critical publication also records locally before publication.
File-backed execution keeps full local history; it is also the portable worker
format. Branch execution keeps its existing full-history path.

## What is stored where

| Data | Immediate query storage | Retained archive |
| --- | --- | --- |
| Experiment, episode, run identity, configuration, outcome | Indexed database rows | Yes |
| Final outcome metrics | Metric result rows | Yes |
| Time-series and per-agent measurements | Metric sample rows with version, units, participant, time and source boundary | Yes |
| Activity and model-attempt metadata | Bounded, paginated analysis rows | Yes |
| Exact model input/output and selected framework event details | Shared content objects, indexed references; fetched when opened | Yes |
| Communications | Content references, publication/projection metadata and per-recipient delivery rows | Yes |
| Space descriptions and advertised claims | Versioned run configuration and analysis rows | Yes |
| Actual information routes and transformations | Separate analysis rows | Yes |
| Pack-defined final state facts and critical reports | Analysis rows or declared report artifacts | Yes |
| Full commit journal, snapshots, replay/checkpoint records, raw domain events | Only after full materialization | Yes |

Decision details retain actions and emitted events. Repeated full observation
snapshots inside decision batches remain in the archive, explicitly marked as
archived in the projection. Exact LLM inputs are retained separately as model
content; the critical store does not duplicate whole growing world views for
every decision.

Content identities include access scope and subject. They are scoped to their
run in storage. Researcher endpoints never grant an agent access to another
agent's messages. Identical scoped content shares references; delivery records
do not each contain a copy of the message body.

## Coverage and integrity

Simulation status, critical publication, archive verification, and history
materialization are separate states. A completed simulation does not imply that
publication succeeded. Upload failures remain visible and retryable.

Publication verifies the portable bundle and binds its projection to the exact
run commit sequence and hash. Critical rows publish atomically with coverage.
Retries use stable identities, reject changed evidence, and do not downgrade
already-materialized history. Archive objects are uploaded and verified before
critical publication claims archive availability.

PostgreSQL keeps verified `(run, sequence, hash)` commit boundaries separately
from full journal rows. Final metrics reference these boundaries; importing
metrics does not require importing journal payloads. Later materialization must
match the same hashes. Deleting a run removes its boundary records as well.

The critical-only run screen provides a timeline, agent/space access graph,
outcomes, charts, model calls, communications, deliveries, and transformations.
The timeline hides routine events by default using the scenario pack's event
presentation metadata. Filtering changes display, not retention. The graph's
message panel queries indexed publications, routing and recipient deliveries;
detailed content loads on demand. Comparisons show indexed metrics and evidence
without claiming that unavailable full histories are identical. Snapshot
inspection and replay remain available after full-history materialization.
Timeline cards and rail markers open a detail panel. Model attempts share the
timeline; their prompts and response are readable directly, while the complete
record remains collapsed. Round labels use recorded decision boundaries from
the critical index, including for existing archived runs. Shared run-wide chart
metrics are listed separately from per-agent series and agent comparisons.
Legacy runs without critical projections retain their existing read path.

## Charts

The framework stores pack-produced measurements; the UI does not recalculate
domain metrics. Queries select a run, metric version, participant and time range.
PostgreSQL reduces the selected range inside the database and returns at most
the requested point budget. Reduction preserves bucket endpoints and extrema.
Missing measurements and out-of-range values are never silently dropped; if
they exceed the budget, narrow the range. Exact queries reject oversized results.

Chart requests do not download the journal, final snapshot, or a series artifact
when indexed samples are available. The existing pack descriptions continue to
define labels, units, display scaling and agent-comparison groups.
Agent state charts have a separate **Load agent state charts** action when full
history is available. Ordinary metric choices do not wait for snapshot loading.
When recorded round boundaries are unavailable, critical charts explicitly use
simulation time. They do not infer rounds from point positions.

## Materialization and backfill

The run screen's **Materialize full history** action queues a durable job. A
separate worker performs it outside HTTP requests and recording recovery.
Jobs have leases, survive process restarts, and expose failed states for retry.
Materialization makes no model calls. It imports the retained original evidence.

```powershell
uv run --extra postgres quorum store materialize --run RUN_UUID
uv run --extra postgres quorum store backfill-analysis --run RUN_UUID
```

Add `--storage-config PATH` when using a nondefault deployment configuration.
Backfill reads existing records and artifacts; it does not rerun the simulation.
Legacy branches and packs overriding engine-only custom projection hooks require
an explicit pack-specific backfill. They remain readable through the full-history
path. Combined portable history exports require archived runs to be materialized
first; their individual retained archive artifacts remain available.

Exact-detail content is packed up to `artifacts.chunk_target_bytes` (also bounded
by `max_upload_bytes`). An individual encoded detail plus its newline must fit
that limit; publication rejects oversized details without truncating them. The
verified archive remains retained when a later critical-publication step fails.
Portable bundle verification currently loads bundle contents into memory;
critical indexing reduces database work but does not make that step streaming.

## Framework and pack API

Storage-neutral contracts live in `quorum.core.analysis`:

- `AnalysisRecord`: namespace/version, kind, entity identity, time, source commit,
  actor/space, access scope and compact structured payload.
- `MetricSample`: key/version, participant, units, time, source commit, value or
  missing reason, optional expected range and recorded round evidence.
- `AnalysisContent`: scoped content identity and exact structured value.
- `AnalysisDocument`: portable projection bound to one run's source boundary.
- `PublicationCoverage` and `PublicationPolicy`: operational status and policy.

Scenario packs supply domain behavior through existing `series`, `series_points`,
`round_metrics`, `state_facts`, and presentation hooks. Optional additions are:

```python
def analysis_records(self, engine) -> tuple[AnalysisRecord, ...]:
    # Pure projection of completed engine evidence; use the pack's namespace.
    return ()

def critical_artifacts(self, config) -> tuple[str, ...]:
    # Logical names of pack reports needed without restoring history.
    return ("my_pack.summary.json",)
```

The default critical artifact hook includes declared presentation panels.
Framework result and metrics artifacts are included separately. Packs must not
write database rows, manage archive jobs, call providers during projection, or
use the reserved `core` namespace. Experiments select policies and scenario
settings; they do not implement persistence or metric formulas.

The storage interface provides `publish_bundle`, `publish_analysis`,
`analysis_publication`, `query_analysis`, `query_metric_samples`,
`metric_description`, `read_analysis_content`, `materialize_archive`, and durable
archive-job methods. Services own pinned-view validation; the authenticated HTTP
adapter exposes bounded critical-analysis/content reads and materialization jobs.

Apply database migration `0010_critical_analysis` through the normal deployment
migration workflow before running this version against PostgreSQL. Validation
status and outstanding checks are recorded in
[the implementation ledger](analysis-publication-progress.md).
Deployment findings and retained-run import measurements are documented in
[Z440 production validation](critical-analysis-production-validation.md).
