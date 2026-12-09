# Orphaned recording recovery

A recording body exception previously skipped the ingestion call after its
`finally` block. The catalog remained queued with `recording_pending=true`, even
though the worker had exited. Deletion described every such row as active.

Recording startup now publishes running status. Exceptions (including keyboard
interruption) attempt evidence-preserving recovery before releasing ownership.
Engine execution holds a per-run local OS lock and durable execution marker from
before run creation through metrics and timing publication. This also covers a
process death after raw ingestion but before terminal status publication.

The UI service starts a separate recovery worker immediately, then every 15
seconds. Each pass handles at most eight local candidate runs, rotating through
candidates so corrupt or busy files cannot starve later runs. It must acquire both
execution and recording locks without waiting and match the recorded execution
hostname before recovering. Legacy files with no recorded hostname are eligible
only when present in this store's local recording directory. Queued runs without
local ownership evidence and recordings belonging to other hosts are not guessed
stopped from their age. Recovery on another host requires its recording directory
and the existing `quorum store ingest --run <uuid> --recover --storage-config <config>` command on that host.

Recovery validates the existing frame hash chain, imports only complete frames,
and retains the entire original stream (including a torn tail) as immutable
managed evidence before removing staging data. Incomplete attempts become
`incomplete`; terminal outcomes are preserved. Corruption, missing files and
storage failures retain their deletion protection and expose a recovery reason.
A successful retry clears that reason. The run detail and discovery lists show
recovery-required status rather than claiming the process is active.

No new SQL migration or scenario-pack logic is required; optional run fields live
in the existing record payload. Deploy the service and bundled frontend together.
The service must have access to the execution host's configured recording root.
Old running rows without raw files or an execution marker still require operator
verification; automatically finalizing them would risk a live remote worker.

A pinned replay-compatibility bridge accepts provenance from the immediately
preceding execution-lifecycle implementation, including its already-supported
artifact-layout variants. All other execution files must still match; changing
the reviewed new lifecycle implementation disables the bridge. Recovery itself
does not claim an incomplete attempt is replay-complete.

Validation: the first sweep exercised exceptions, process death, torn/corrupt raw
streams, live ownership, remote-host exclusion and API deletion on both backends.
The second covered normal engine runs, deterministic replay, bundle transfer,
concurrent reconcilers, interrupted staging removal, completed-state preservation,
keyboard interruption, and the browser recovery/status/deletion path on both
backends. Frontend type/lint/build and Python lint/type checks passed. A replay
check invalidated by an in-flight source edit was rerun with stable source.
The older artifact-layout bridge's test now explicitly verifies rejection after
its pinned recorder has changed, rather than assuming an expired bridge remains
active. Its production acceptance rules were not widened.
