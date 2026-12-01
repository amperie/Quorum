# Live Ray run progress

New Ray launches show each run's phase, committed decision rounds, recorded model
attempts (successful/total), failed attempts, retries, time since meaningful
activity, and an estimated remaining time. Failed attempts include failures that
later recover; they do not mean the run failed. Retries count recorded attempts
after attempt 1. A model request still in flight is not counted until recorded.

Phases distinguish queued/starting, preparation, simulation, final artifacts,
worker storage, publishing, export, coordinator import, and terminal outcomes.
The last-activity clock measures a phase change, committed round, or recorded
model attempt. Heartbeats do not reset it. Long calls or storage operations can
therefore legitimately show an increasing activity age.

The simulation estimate uses elapsed simulation time per committed round and
remaining rounds, scheduled across the configured parallel slots. Queued runs
use the median observed round rate. It can estimate progress before any entire
run finishes. Startup is labelled learning; stale simulation telemetry suppresses
its numeric estimate. Round costs can change, so estimates remain provisional.
Worker saving/export and serial coordinator imports have separate estimates,
learned from completed phases. They are not a single promised finish time.

Workers send small counter snapshots through one zero-CPU Ray actor, with at
most one pending update per worker and one retained snapshot per run. Prompts,
responses, credentials, and scientific records are not transported by this
channel. Optional telemetry failures warn without stopping execution. The
coordinator polls independently while importing results. Full per-run summaries
are logged every ten seconds; small terminals prioritize active rows.

This requires a new launch using the updated code. It does not attach to or
change experiments already running.

## Validation

Two bug sweeps covered (1) attempt/round accounting, ETA scheduling, meaningful
activity aging, and delayed terminal updates; (2) bounded transport, telemetry
failure/recovery, cleanup, and updates during blocking result imports. Local
real-Ray tests use fake models, exercising telemetry and result import without
provider costs or changes to the remote experiment. Exact replay is also checked
by the existing toy integration test.
