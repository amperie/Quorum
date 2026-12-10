# Whole-run Ray execution

Ray is included in the standard dependencies for `q`. Serial execution remains the default.
Each Ray task executes one complete simulation with the existing engine and pack.
The coordinator assigns run identities, arms, and paired seeds before dispatch.
Results may arrive in any order; the experiment manifest retains input order.

Result publication validates the incoming dependency graph and cross-store
logical identities, without rescanning unrelated event histories. An unfinished
recording in the destination does not block imports from other runs. Failed
imports retain received result bundles under the backend recording root's
`ray-results/` directory, and the terminal reports the recovery path.

The experiment UI includes **Charts across runs**, with a metric selector,
per-run colors and visibility controls. Recorded series and numeric summary
metrics are available; summaries appear as points at the planned horizon and
are labeled accordingly. Incompatible definitions/scopes use separate plots.
The view supports up to 100 recorded runs and explicitly reports missing data
and failed experiment manifests, including failures before any run was imported.

## Local execution

Run an experiment with up to ten local workers, without editing its YAML:

```powershell
uv run --locked --no-dev q configs/market/market_scale_10x100_experiment.yaml --ray-workers 10
```

`--ray-workers N` accepts 1–256 and overrides the YAML backend, mode, address and
parallel-run limit, selecting local Ray. Other execution settings are preserved.
It does not multiply the number of runs or parallelize agents inside a run.
Custom pack-owned studies do not support this override and reject it explicitly.
Use `q -h`, `q --help`, or `q` alone for detailed usage.

The terminal reports runtime startup, submitted runs, result collection, and
finished-run counts/percentages, with separate success, failure and incomplete
counts. While waiting for workers, it updates every ten seconds with in-flight
and queued counts and elapsed time. In-flight includes tasks awaiting worker
startup; percentages measure finished whole runs, not simulation rounds.
A rough ETA uses observed completion throughput after the first successful run;
it is unknown before then or after failures, and can vary substantially when
runs differ in length. Each coordinator message includes a batch ID; per-run
messages include the run UUID, seed and arm. Ray's informational startup chatter
is suppressed while warnings and errors remain visible. During startup or result
ingestion, the console heartbeat repeats the last identified operation with its
age, rather than an anonymous "Still running" message. Fresh progress suppresses
redundant heartbeats. Progress goes to stderr (or the `--live` dashboard), leaving
stdout available for the final JSON result.

Alternatively, configure Ray in the experiment YAML:

```yaml
workflow: experiment
base_config: toy.yaml
seeds: [1, 2, 3, 4]
execution:
  backend: ray
  mode: local
  max_parallel_runs: 2
  max_parallel_imports: 3
  cpus_per_run: 1
```

`base_config` is relative to this YAML file. By default, the pack defines experiment arms.
For packs without predefined arms, or an explicit experiment design, add:

```yaml
arms:
  - arm_id: baseline
    overrides: {}
```

Overrides use the existing generic config merge and pack validation. Arms cannot
replace the paired seed. An explicit baseline makes independent seed sweeps
available to every pack, including the market pack.
The same `execution` block can be added to a single-run YAML passed to `q`.
Execution settings are removed before scientific configuration is recorded;
they do not change agent order, seeds, or pack behavior. Older low-level run
commands and pack-owned custom study workflows do not use this adapter.

Local mode explicitly starts a new Ray instance; it does not silently attach
to another instance via `RAY_ADDRESS`. Its logical CPU capacity equals
`max_parallel_runs * cpus_per_run`. Choose this within the machine's available
CPU and memory capacity; it is not physical CPU isolation. The coordinator
shuts down the instance when finished.

## Existing clusters and managed services

### Dependencies and local workers

Default local tasks use the coordinator's installed Python environment, including
optional extras. This task-level interpreter setting overrides Ray's automatic
`uv run` environment reconstruction, which can omit extras installed earlier.
For the negotiation experiment, launch with
`uv run --extra bedrock --extra postgres q configs/market/market_negotiation_10x100.yaml --live`.
The extras also ensure the coordinator has the required SDK and storage drivers.

Explicit `execution.runtime_env` dependency settings (`pip`, `uv`, `conda`,
`container`, `image_uri`, or `py_executable`) are preserved. Remote mode never
copies the coordinator's interpreter path. Provision matching environments on
cluster nodes, or specify Ray dependencies through `runtime_env`, for example
`pip: ["boto3[crt]>=1.39,<2"]` alongside the matching Quorum installation.
When combining `runtime_env.pip` or `runtime_env.uv` with a coordinator launched
by `uv run`, set `RAY_ENABLE_UV_RUN_RUNTIME_ENV=0` before launching the process:
Ray otherwise rejects that combination. Do not put secret values in runtime YAML.

The live header shows startup, execution counts, and result import separately.
In-flight tasks may still be starting; the count does not prove model calls.
An unknown ETA is expected until a run finishes importing. Engine completion
also does not establish model success: check model-call statuses and the market's
`technical_acceptance` result. With `stop_on_error: true`, an exhausted failure
halts later model calls in that run, although the engine may finish its rounds.

```yaml
execution:
  backend: ray
  mode: remote
  address: ray://cluster.example:10001
  namespace: quorum
  max_parallel_runs: 4
  cpus_per_run: 1
  task_timeout_seconds: 3600
  max_result_bytes: 268435456
  runtime_env: {}
```

Use a native Ray address (`host:port` or `auto`) from an environment able to
join the cluster, or a Ray Client endpoint (`ray://host:port`) from a workstation.
A third-party service is supported when it exposes that Ray connection interface.
Use its SDK/tunnel and authentication setup as required by the provider.
An HTTP dashboard/Jobs API endpoint is **not** interchangeable with Ray Client;
this version rejects HTTP URLs and does not implement provider-specific Jobs
submission or provisioning. No managed provider is implicitly selected or billed.

`runtime_env` passes through to `ray.init` for Ray-supported dependency and
environment setup. Provision the same Quorum source tree, lockfile, Python version,
dependencies, and installed packs on workers. A checkout and a wheel have different
code fingerprints: use the same layout on coordinator and workers. Runtime and
source mismatches, including the pack's own provenance, fail before simulation/model calls. Keep credentials in the
provider's secret/environment mechanism, not tracked YAML. Backend credentials
are not sent to workers; model-provider credentials must be available there.
Remote completion detaches the coordinator without shutting down the cluster.

Official interfaces: [Ray Client](https://docs.ray.io/en/latest/cluster/running-applications/job-submission/ray-client.html),
[runtime environments](https://docs.ray.io/en/latest/ray-core/handling-dependencies.html).
Windows multi-node support remains experimental; prefer Linux for distributed
clusters. See [Ray platform support](https://docs.ray.io/en/latest/ray-overview/installation.html).

## Evidence and failure semantics

Workers execute `EngineRuns` against isolated temporary file stores, including
normal commits, events, observations, model responses, metrics, and artifacts.
Each completed or engine-failed run returns a portable bundle. The coordinator
validates identities, configuration, fingerprints, checksums, and result summaries,
then imports it through the configured storage backend. Existing inspection,
reporting, export, and exact replay consume the same records. No pack imports or
special-case market rules occur in the scheduler or transport.

Only the coordinator imports results, so remote workers need neither shared
paths nor access to PostgreSQL/MinIO. Identical metric definitions registered by
different workers may have different registration timestamps; import retains
the existing timestamp and still rejects differences in all semantic fields.

Simulation concurrency is bounded by `max_parallel_runs`. The coordinator imports
up to `execution.max_parallel_imports` run bundles concurrently (default **3**,
range 1–32); set it to 1 for sequential imports. This applies to local and remote
Ray execution. Simulation dispatch continues while imports run, with at most two
waves of outstanding simulation/result references. Completed results wait in Ray's
object store until an import slot opens; only active imports materialize bundles
in coordinator memory. Each import publishes atomically and reports its own
failure. Coordinator shutdown waits for active imports before closing storage.

`storage.artifacts.import_workers` separately limits object transfers **per import**
(default 4), so the defaults allow up to 12 simultaneous object transfers across
three imports. Packing happens before this upload pass. Reduce either setting if
memory or storage throughput becomes the bottleneck. Serial execution does not
use this import pool.

`max_result_bytes` defaults to
256 MiB per run; both worker export and coordinator ingestion enforce limits.
`max_result_bytes` limits only the compressed ZIP transferred by Ray. Workers
inherit `storage.artifacts.max_upload_bytes` (per artifact, including the raw
recording) and `storage.artifacts.max_bundle_bytes` (total expanded bundle) from
the coordinator. These storage limits are independent of the transfer limit;
backend credentials are not passed to workers.

For large recordings, configure the destination deployment YAML:

```yaml
storage:
  artifacts:
    max_upload_bytes: 10737418240  # 10 GiB per artifact/raw recording
    max_bundle_bytes: 21474836480  # 20 GiB expanded bundle, including metadata
```

The ten-run market experiment sets `execution.max_result_bytes: 10737418240`
(10 GiB). Other experiments retain the 256 MiB transfer default. The limits are
ceilings, not memory reservations; concurrent large results can exhaust memory.
Bundles are transferred in memory, and backend limits also apply. This is not
a streaming artifact transport: budget memory for concurrent returned bundles.

Ray task retries are disabled to avoid silently repeating paid model calls.
Infrastructure failures are reported as incomplete experiment entries; worker
temporary evidence is not a durable partial-run recovery mechanism. Timeout
includes scheduling/queue time. On timeout, the batch stops, outstanding tasks
are cancelled, and undispatched runs are recorded as incomplete. Cancellation
cannot revoke a request already accepted by a model provider. Driver/cluster
crashes require explicit recovery; no automatic resume or exactly-once claim.

Model concurrency remains per run: four concurrent runs with a model limit of
four may issue sixteen calls. This version has no cluster-wide provider limiter.
Use conservative run concurrency against your provider quota. Ray preserves
recorded replay, but repeated fresh live-model executions can still differ.

## Validation

Tests: `tests/test_ray_execution.py`. Real local Ray tests cover toy and market
experiments, serial equivalence, stored replay without provider calls, and the
single-run and experiment `q` paths. Transport tests cover duplicate ingestion, identity and
size limits, code/runtime mismatch, reverse completion, bounded submission,
worker errors, cancellation, and timeouts. The existing-cluster test starts an
independently owned local cluster and checks it survives coordinator detachment.

### Phase 1: configuration and workers

- Bug sweep 1: strict config, connection modes, explicit CPU/run limits.
- Bug sweep 2: isolated storage, code/runtime checks, bounded transfer.
- Validation: 9 initial focused tests and lint passed.

### Phase 2: scheduling and storage

- Bug sweep 1: stable arm/seed/run mapping, reverse completion, serial compatibility.
- Bug sweep 2: bundle identities, duplicate delivery, semantic metric-definition
  conflicts, and exact replay. Fixed independently registered definition timestamps.
- Validation: worker transfer/replay tests passed for two packs; 19 existing
  CLI/experiment regressions passed; real local Ray matched serial toy results.

### Phase 3: failure handling and end-to-end integration

- Bug sweep 1: task failures, bounded dispatch, timeouts, cancellation, disconnect
  cleanup. Cleanup now continues if an individual cancellation request fails.
- Bug sweep 2: CLI routing, remote lifecycle, result-evidence consistency, external
  pack provenance, and pack independence. Added explicit experiment arms for packs
  without predefined arms and checked pack fingerprints before worker execution.
- Final acceptance exercises both packs, both `q` workflows, model concurrency
  four, and connection to an independently owned cluster. No live model calls.
- Final Ray/CLI/experiment acceptance: 39 passed in 113.15 seconds. Additional
  tampered-summary transfer/replay checks: 2 passed. Results are in ignored local
  `data/ray-final-tests.xml`, `data/ray-regression-tests.xml`, and
  `data/ray-bundle-tests.xml`.

The broader regression pass completed with 357 passed and one remote-backend
skip. Bundle regressions completed with 12 passed and one remote-backend skip.
Type checks passed across 30 files; changed-file lint and whitespace checks passed.
PostgreSQL/MinIO and a third-party managed provider were not provisioned for this
validation; their deployment-specific behavior is not claimed as tested.

### Pre-merge bug sweep 1: failure handling

Reviewed bounded submission, timeouts, failed cancellation, and shutdown.
Fixed timeout cancellation errors interrupting the remaining per-job outcomes.
Regression coverage now disconnects cancellation while checking that every
pending and undispatched job still receives an incomplete outcome.

### Pre-merge bug sweep 2: lifecycle and optional imports

Reviewed serial dispatch, direct adapter calls, and experiment consumer errors.
Ray is imported only after explicit Ray selection. Both direct execution adapters
reject serial settings, and the single-run adapter does so before storage writes.
Fresh-process tests block every Ray import while executing serial runs and
experiments. Experiment orchestration now explicitly closes its execution iterator
on consumer errors, ensuring outstanding tasks are cancelled promptly.

Pre-merge validation: 56 passed, one PostgreSQL/MinIO integration skipped (no
remote test configuration); changed-file lint, type checks, and whitespace checks
passed. This includes real Ray runs, external-cluster detachment, recorded replay,
serial import isolation, and both failure-handling regressions.
