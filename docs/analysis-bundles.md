# Share an experiment with an AI

Open an experiment and choose **Share with an AI**. Copy the **Agent download URL**
or select **Download analysis ZIP**. On HTTP LAN sites where clipboard access is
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
