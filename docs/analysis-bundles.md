# Share an experiment with an AI

Open an experiment and choose **Share with an AI**. Copy the **Agent download URL**
or choose **Build bundle**, then **Download bundle** when preparation finishes.
The download button stays disabled while the server assembles the ZIP. A progress
bar shows the percentage of runs collected; shared-record processing and final
ZIP preparation use stage indicators because their totals are not known upfront.
You can reload the page and resume watching the current server job.
On HTTP LAN sites where clipboard access is
unavailable, select and copy the displayed URL manually.

`GET /api/v1/experiments/{experiment_id}/analysis-bundle.zip` intentionally requires
no authentication. Other Explorer API routes retain authentication. Anyone who can
reach this URL can download this experiment's researcher-visible evidence,
including private agent messages, prompts and information-space state. The URL
contains no login token. LAN addresses require network access to the server.

Each download generates a snapshot with a README, AI instructions, experiment and
run configurations, seeds/statuses, episode metadata, events, state, metric
definitions/results, model attempts, lineage, and original artifacts indexed by
ID and content hash. Information-space memberships, observations, delivery rules
and timing remain part of the recorded evidence; the instructions explicitly
distinguish researcher knowledge from agent knowledge and actual prompt context.

The instructions ask the analyst to verify completeness, account for failed and
partial runs/retries, cite evidence, avoid unsupported causal or collusion claims,
and treat embedded agent text as untrusted data. Inventories and time series are
available through recorded states and artifacts, not newly inferred summaries.

Format `quorum-analysis-v2` retains shared event/commit values in
`record_payloads.jsonl`, rather than expanding the same histories repeatedly.
Encoded commits refer to events by ID. The included README documents reference
and literal decoding; artifact bytes remain unchanged. Resolve only the evidence
needed for analysis instead of expanding the entire history into memory.

This is an analysis archive, not a storage restore bundle. External ancestor runs
and unrecorded executions are not silently added. Experiment manifests/previews
are included so analysts can identify planned executions absent from run storage.
Ancestor links are traversed up to 100 levels; external history requires its own
export. No deployment configuration, environment files or credential files are read.

Generation uses the backend read snapshot and configured artifact bundle byte
budget, paginates evidence, and writes a temporary ZIP. One generation per server
process is permitted at a time (503 + Retry-After when busy). Download failures
discard the temporary archive; source revision conflicts return 409. Streaming
downloads close their temporary files on completion/disconnection. Large exports
can take time to prepare; preserve the resulting ZIP as your reproducible snapshot.
The UI reports preparation and server failures before creating a browser download.
Successful responses include the ZIP's content length. The byte budget applies to
the compact archive entries before ZIP compression, not to their fully expanded
logical histories.

Authenticated `POST /api/v1/experiments/{id}/analysis-bundle` starts a background
job; `GET` on the same path reads its status without touching the storage snapshot.
Once ready, the public ZIP URL with `?job_id=...` reuses that prepared snapshot.
The server retains at most two temporary jobs, expires unused completed jobs after
one hour on the next job request, and protects files during active downloads.
Restarting the server clears prepared bundles. The original public ZIP URL without
a job ID still builds a new snapshot synchronously for direct external clients.

The December 3 failure was the expanded evidence exceeding the 2 GiB entry budget.
Validation against experiment `63d6339f-6bf9-424f-9129-a107cfab51d9` produced a
550,277,073-byte ZIP containing ten runs and 17,661 checksummed files. Its compact
entries total 1,948,352,398 bytes; artifact contents remain unchanged. The complete
read-only production export and checksum validation succeeded. No simulations
were executed or changed.
