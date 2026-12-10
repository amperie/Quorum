# Running the Quorum explorer

Runs published with critical-only materialization show coverage for immediate
analysis, the verified archive, and full history. Charts and paginated activity
are available immediately; exact model content loads when opened. Use
**Materialize full history** to prepare journal/snapshot inspection and replay.
See [publication and archive controls](critical-analysis.md).

## New features on existing runs

Refresh the application to use the latest UI (restart a running server after a
backend upgrade). Existing runs keep their recorded configuration and evidence:
editing YAML or upgrading Quorum does not add descriptions, claims, system
prompts, tool calls, or loop history to old records. Missing content remains
explicitly unavailable. Reading an old run is separate from exact replay, which
requires compatible code/runtime provenance.

Create a new run to exercise the framework runtime. Supply space descriptions and
advertised capabilities in the scenario config; set a model actor's
`params.runtime: loop` to enable the generic tool loop. The default is `single`.
Use a fresh output path or normal new-run workflow. The offline
[space-description example](../configs/market/market_space_descriptions.yaml)
demonstrates authored claims and transformations with fake responses; see
[runtime configuration](agent-runtime.md#market-configuration) for loops.

## Runtime and space evidence

Space directories, graph details, message lists, timeline events, and agent views
show authored descriptions and advertised capabilities. Claims are distinct from
recorded permissions and actual transformations.

A decision detail includes **Framework system prompt**, **Model prompt**,
**Conversation history**, **Model response**, and **Structured model output** when
recorded. Calls follow their recorded sequence. Intermediate tool requests are
labeled separately from final decisions. Tool evidence includes arguments,
results/status, and relevant space details; turn evidence includes call/action
counts and completion status. A staged proposal or recorded decision is not proof
of publication, delivery, or trade execution. Those have separate engine events.

Run timelines and charts default to **Decision steps**. The **Timeline axis**
selector switches to simulation time while preserving the exact selected range
and filters. Steps are one-based recorded engine decisions, not estimates from the
planned horizon. Events between decisions use the preceding step; chart positions
within a step preserve relative simulation time. Timeline cards retain event order
and use content-sized spacing. After the last decision, events are
labeled **After step N** rather than inventing further decisions. Runs without
decisions or with overlapping decision timestamps use time as an explicit fallback.

Packs may declare task-round boundaries. Those appear as round groups and jump
buttons; a task round can contain several decision steps. Technical evidence,
cross-run comparisons and final summary metrics retain their original units.
Exact timestamps remain available in evidence and chart tooltips.

The explorer selects installed scenario presentation by the recorded experiment's
scenario and version. Install third-party packs in the **UI server's** environment
as well as the runner, then restart the server after package changes. Compatible
packs supply labels, units, outcomes, summaries and chart decoders; other packs
retain generic evidence access. See the [AI pack guide](specs/contracts/creating-a-pack.md) and
[presentation contract](specs/contracts/scenario-presentation.md). Scenario YAML alone cannot
register new visual components or turn arbitrary exported JSON into a chart.

Use the canonical repository on `main`. Install the web extra (and the PostgreSQL extra when that backend is selected):

```powershell
cd E:/Programming/agent_swarm/Quorum
uv sync --locked --extra web --extra postgres
uv run --locked python -m quorum ui init-token --config config.yaml
uv run --locked python -m quorum ui start --config config.yaml
uv run --locked python -m quorum ui status --config config.yaml
uv run --locked python -m quorum ui stop --config config.yaml
```

`start` launches a hidden background UI server and waits for authenticated readiness. It prints the URL and log filename, never the token. Open that URL and copy `QUORUM_EXPLORER_TOKEN` from your configured `.env` into the login field. Login exchanges the token for a 30-day HttpOnly, SameSite browser session cookie; the token is then cleared from browser memory. Disconnect removes the cookie. Rotating the configured token invalidates existing sessions. HTTPS sessions use Secure cookies. `init-token` appends a generated token only when the configured variable is absent/empty and preserves other secrets. Existing nonempty tokens are never replaced. Environment interpolation is disabled.

For foreground operation, use `quorum ui serve --config config.yaml` or the backward-compatible `quorum serve --config config.yaml`. Ctrl+C stops a foreground server; `ui stop` also works. These commands manage only the UI server, not PostgreSQL, MinIO or simulation workers. Use the existing storage administration commands to provision the selected backend first.

## Configuration

All deployment settings come from the selected YAML file. Relative paths are resolved against its directory, not the caller's working directory. Secrets come from `storage.secrets_file` (default `.env`); `web.token_env` selects the secret variable name. No credentials are embedded in run profiles.

```yaml
web:
  host: 127.0.0.1
  port: 8000
  token_env: QUORUM_EXPLORER_TOKEN
  expected_store_id: null
  max_response_bytes: 8388608
  max_request_bytes: 65536
  log_file: ./data/ui/server.log
  startup_timeout_seconds: 30
  shutdown_timeout_seconds: 15
  control_timeout_seconds: 5
storage:
  backend: file
  secrets_file: .env
  file:
    root: ./data/quorum
```

The default bind address is loopback (`127.0.0.1` or `::1`). Set `web.host: 0.0.0.0`
for network access and configure `web.allowed_hosts` with browser hostnames/IPs
(or `["*"]` to accept any Host header). The [Linux setup script](linux-setup.md)
configures network access automatically. Token authentication remains required.
Start/stop probes use localhost when bound to all interfaces. Stop the server
before changing its address or token, then restart. A second start returns the
existing instance. Stop authenticates, verifies configuration and instance IDs,
and never kills a process based on a stored PID. Lifecycle endpoints do not modify
research runs. Errors/timeouts are not confirmation that the server stopped.

## Inspecting results

The **Experiments** page supports checkboxes, **Select all loaded experiments**, and
**Delete selected experiments** (up to 100 experiments per action). Selections are
preserved when loading another page; select-all applies only to experiments already
loaded. Each card and experiment overview also has a single-experiment delete action.
The confirmation previews the total experiments, runs, and owned artifacts to remove.
Deletion also removes their episodes and experiment metadata. Active runs, pending
recordings, saved analyses, and dependencies outside the selection block the action.
Changes after preview require a fresh confirmation. Pending artifact cleanup can be
retried without submitting a new deletion selection. Ordinary run deletion continues
to retain its experiment.

Hover over chart points (or a recorded-series line) to see the series/run, axis
values with units, and available expected ranges, missingness, or sample counts.
Line hover identifies the nearest recorded point rather than interpolating a new
measurement. Keyboard focus also shows point tooltips; Escape dismisses them.
Selecting a point still requests its exact recorded timestamp and value.

Market runs show **Allocative efficiency** beside their names in the run list and
experiment matrix. This is the unique recorded final whole-run percentage, rounded
to two decimal places for display. Running/queued runs show Pending; absent,
undefined, ambiguous, or incomplete results show Unavailable rather than zero.
The underlying stored metric remains unchanged.

Opening a run now starts with **Overview**: its condition, execution status,
planned simulation end time in seconds, and explained outcomes declared by its
scenario pack. Fields without a declared interpretation are not promoted to
headline cards. A completed run and a scientifically eligible measurement are
different: unavailable outcomes keep their reasons.

Below the outcomes, **What changed during this run** compares pack-defined facts
from initial and latest recorded snapshots. Select a participant or include
unchanged facts. This comparison does not reconstruct intermediate world state.

The **Run timeline** reads vertically in simulation order. Cards show readable
actions and important values; related records in the same committed transition
can share a card. Select one to open its detail panel, then inspect agent knowledge,
the previous recorded decision, model instructions/responses, or the original
publication behind a delivery. Closing detail restores your position and focus.
Internal IDs and complete objects remain under technical evidence.

Filter by participant involvement, category, information space or time range.
Routine events are hidden by default and can be restored. **Load more activity**
appends a bounded page of matches. Filters search all recorded events in the
selected range before pagination, and the status shows total matches and total
events. Filter choices also come from the whole selected range. The small activity
overview remains a navigation aid for loaded cards. **Jump to time** starts a new
range there. Participant involvement
does not mean the participant received every event shown. Agent knowledge uses
its own recorded observations and shows when they were captured.

Delivery headlines include the recorded publication's description and recipients.
Successful deliveries inherit the pack's routine flag; held/skipped outcomes stay
visible. Missing publication links retain the generic event instead of guessing.
Very large runs that exceed the configured `max_event_range` activity budget fail
explicitly; increase that budget or use advanced event inspection. Counts are never
silently based on a truncated scan.

**Run charts** is available directly in Overview and Timeline & decisions. Select
**Show recorded charts**, choose a series, then select a point for its exact value
and to start the timeline at that time. Chart definitions and units come from the
pack; chart samples are fetched only when a series is selected.

The **Timeline & decisions** tab includes the same timeline plus collapsed
**Advanced timeline inspection** for the existing boundary/perspective controls.
Opening or inspecting a run reads recorded evidence; it never reruns a simulation
or calls an AI provider.

Within **Advanced timeline inspection**, choose an event or **Inspect time**
to read the available state/agent view at that boundary. Checkpoints
and model prompts/responses also load on request. Merely opening a run or timeline
does not fetch chart samples or model prompts. Its compact state comparison is
computed on the server from recorded snapshots.

**Technical evidence** contains raw metrics, full configuration/provenance,
downloadable files and parentage. Technical file/metric pages and advanced event
pages replace the displayed page. The main activity timeline appends only when
you request another page. Use the technical first-page control to
return. Identical concurrent requests share work, and completed run tabs reuse
their pinned results. Refresh captures a new view; stale server reads still fail
closed. Changing the run-list scope closes the previous run's details.

Scientific labels, units, condition definitions, comparisons and snapshot-series
decoders come from [scenario presentation hooks](specs/contracts/scenario-presentation.md).
The shared UI contains no E1 condition names, reference-price assumptions or
market snapshot decoders. Packs without compatible metadata keep generic evidence
access without guessed scientific narrative.

Select an experiment in the sidebar, then select an episode/seed. The
experiment panel has three views:

- **Results explained** computes descriptive E1 comparisons from recorded
  `experiment_metrics.json` artifacts. It names each condition, explains the
  price-deviation metric, shows treatment-minus-baseline differences and links
  to the source evidence. The text changes with the results, including zero or
  adverse effects. It does not call a model to generate a narrative.
- **What happened** aligns run lanes on simulation time. Markers identify
  publications, deliveries, decisions, holds, orders, trades and other recorded
  events. Adjust the time window or event category and page each lane separately;
  markers represent the loaded pages, not every event in the experiment.
  Dashed connections show actual parent/child checkpoint relationships. Paired
  experimental conditions are separate runs, not automatically branches.
- **Evidence & technical details** opens the existing run inspector and downloads
  source metrics using the same pinned read view.

Select a timeline marker or listed event to inspect its fields, then choose
**Inspect state / agent view at this event**. This pins the event's source commit,
time and phase. Inherited events stop at their recorded checkpoint boundary.
An event does not guarantee a world snapshot exists at that instant; the inspector
still identifies the observation time and any unavailable evidence.

Automatic explanations currently support E1's complete 50-interval primary
window (34 measured samples). Missing, failed, duplicate, branched or incomplete
conditions remain unavailable. Comparisons additionally require compatible
configuration, seed, episode, code/runtime provenance and execution mode. A
single seed is a case study, not evidence of a reliable population effect; live
and fake/scripted results are identified separately. Replay success is not
inferred. Other scenarios retain generic evidence and timeline views.

Episode discovery is independent of the run-table filters. The experiment panel
supports up to 20 selected runs, subject to the read-view ancestor limit; larger
episodes require individual run inspection. Refresh to acquire a new consistent
view when records change. This is recorded-history inspection, not a live stream.
Use **Branch this run** on a compatible run for the separate, explicit
[branch launch workflow](run-branching.md).

Filter runs globally, open one run, or select the baseline first and treatment second and choose **Compare selected**. Swap the baseline explicitly if needed. Full-run metric differences are descriptive; incompatible versions, horizons or provenance suppress numeric differences.

Enter a simulation time in seconds (up to six decimal places), use the slider, click an event, or activate a chart point with Enter/Space. Events pin the exact source commit as well as time/phase; shared time updates both comparison lanes. Filter and page timelines by actor/type/space. Inherited history retains source run IDs and stops at the ancestor checkpoint cutoff.

Choose researcher state or a recorded agent/monitor perspective and supply its subject ID. The inspector shows the actual observation time. Existing runs contain initial/final world snapshots and decision-time agent views; unavailable intermediate snapshots or monitor views remain explicitly unavailable. Recorded model calls show status, usage and prompt/response evidence. They never call a provider.

Recorded state and other structured inspection details use an on-demand tree.
Expand a field to inspect it; arrays and objects show 50 entries per page, and
closing a branch releases its rendered children. Strings preview at most 1,000
characters and nesting previews stop at 20 levels. These are display limits only:
use the artifact downloads for the complete recorded data. The viewer no longer
pretty-prints an entire snapshot into the page. Network response and server-side
inspection limits still apply; this change bounds browser rendering, not snapshot
storage or response size.

Large-state browser regression coverage uses 10,000 records and a 500,000-character
field, checks bounded DOM size, paging, collapse cleanup, safe literal text,
remaining control responsiveness and mobile layout. All 10 browser cases passed
on file and PostgreSQL/MinIO, along with 13 migration integration checks.

Charts use registered, source-backed series: bound metric-series v1 artifacts and recorded market price/volume samples. Sampling reports original/returned counts; selecting a plotted point fetches its exact original value. A chart is not automatically the primary horizon-averaged outcome. Scalars remain full-run outcomes while inspecting earlier times.

Refresh after a read-view conflict; the explorer does not combine panels from different store revisions. Large comparisons reject work beyond `storage.query.max_event_range`; inspect a narrower API time range instead of interpreting a partial first-divergence result. Large downloads obey the configured byte budget. File and remote reads prioritize consistency and can take several seconds; no large-store performance claim is made.

Checkpoint metadata and lineage can be inspected, and compatible recorded runs
can create independent continuations. Comparisons support multiple run series,
fork markers and visibility controls. Matched continuation summaries are
descriptive; saved statistical analyses remain deferred. Missing memory, unknown
cost and absent recordings are never invented.

The default run list uses pack-defined condition names when available. The planned
end time is a simulation endpoint, not necessarily elapsed duration. Exact run IDs
and configuration remain in Technical evidence. Comparisons lead with recorded
event/observation/action/snapshot differences; raw numeric tables are under
Technical comparison evidence. State inspection is explicitly requested.

## Deleting runs

Each run row has a **Delete** button. For bulk deletion, tick run checkboxes (or
**Select all loaded runs**) and choose **Delete selected**. Selection covers only
loaded rows, never unseen matches; each operation accepts at most 100 runs.
Review the run names/IDs and owned artifact count, then confirm permanent deletion.
Cancel leaves the backend unchanged.

The same workspace token authorizes deletion. Runs and their owned evidence are
removed from the configured backend; experiments and shared artifact bytes still
referenced elsewhere are retained. Active/queued runs and pending raw recordings
are blocked. Surviving child runs, saved analyses, or artifact dependencies also
block deletion. Select a parent and its children together to delete that group;
unselected descendants and analyses are never implicitly deleted.

A changed backend revision invalidates confirmation: cancel and request a fresh
preview. Bulk deletion applies one backend deletion plan, preventing a blocked
selection from being partially deleted. Artifact cleanup can remain pending when
object storage is unavailable; the UI reports the operation ID and offers **Retry
cleanup**. Normal backend maintenance also completes pending jobs. Retrying the
same confirmation is idempotent, including after a lost response.
# Event context and recorded knowledge

Delivery details surface message content and recipients above the technical record.
Action confirmations also show the acknowledged command when its recorded identity
matches the original publication's command. Acceptance does not imply execution.

From any timeline interaction, use **World at this event** or **Information spaces
at this event** to inspect the latest recorded snapshot at or before that boundary.
The panel shows both the snapshot and event times; it never reconstructs missing
intermediate state. Select a space to see its readers, writers, and up to 20 latest
recorded projections. Scheduled availability is not proof of participant receipt.

Agent knowledge panels list configured readable and writable spaces separately
from messages actually present in the recorded view. Runs without named spaces
show public/private delivery-channel counts instead. Market-owned summaries expose
available cash, pending settlement, own orders, value signals, and announcements.
The fact-change comparison covers only pack-defined comparable facts, not every
message. Full recorded observations remain available under technical details.

Refresh restores the experiment, run, detail tab, selected interaction, or comparison from the URL, using a fresh recorded read view. The state-change table shows the last snapshot time at which each value changed; these are observation times, not inferred transaction timestamps.


## Loading and full-run activity

Startup shows an explicit connection screen while the store context loads. A
connection that does not respond within 30 seconds returns to the sign-in screen
with an error. PostgreSQL ingestion no longer holds up explorer reads: browsing
uses the last committed catalog until the new recording is published atomically.
This does not eliminate CPU/network contention or the file backend's catalog lock.

Experiment evolution has one lane per recorded run, not per agent. Activity bars
count matching events throughout the selected window, independently of the first
50 event details. Select a bar to zoom into that interval. Dots represent loaded
details, and **Load more event details** adds to them. Category/routine filters
apply to the activity summary; the summary respects the configured scan budget
and reports failures instead of presenting a truncated count as complete.

Chart tooltip values and expected bounds use at most two decimal places. Stored
measurements, timestamps, selection and exports retain their original precision.

## Agents, spaces and information events

The **Agents & spaces** tab automatically lays out configured agents and named
information spaces. Select a node to inspect read/write access and overlapping
membership. Access is not proof of receipt. The graph is bounded to 40 nodes per
column and 200 connections; search or focus a node to narrow a large graph.

Beside it, choose a task round (or a recorded decision step for other packs) and
filter by information stage. Selecting a space or agent also filters the events.
Published is blue, routed is purple, delivered is green, and held/skipped is orange;
text labels and a legend explain each stage. Event counts are not unique-message
counts: one message can generate several recorded transitions.

Click an event dot or card to open its recorded content. Routed and delivered
messages show before/after payloads when the parent can be matched by recorded
identity, plus configured redaction/delay details. Source content is researcher
evidence and may not have been visible to the recipient. Missing parent evidence
is explicitly marked; the lookup is bounded to 1,000 candidate records. Close or
Escape returns focus to the initiating dot/card. Lists contain at most 25 events
per page; details load only when selected. Small screens stack the graph and flow.

Transformed transfers are called out on their event cards with source/destination
spaces, removed fields and delays. Details distinguish the original published
version from the immediate input to the selected routing step and the final version
at that event. For chained routes, the original is matched by source identity,
not assumed to be the previous space's already-transformed content. Original and
immediate-parent lookups each inspect at most 1,000 candidates; missing content is
explicitly marked. The final version means the selected event's destination, not
an inferred last destination elsewhere in the run.

Selecting an information event also switches the graph to that event's recorded
exchange without changing the list filters. Delivery highlights its space and
confirmed recipients; routing highlights source/destination spaces and a purple
route arrow; publication highlights a writer only when its identity is recorded.
Potential readers are not inferred to have received a published/routed message.
Closing the detail, changing the round/stage, or clearing the event highlight
restores the configured-access view. Raw payloads and Original/Before/Final version
contents are expandable, with readable pack explanations shown first.

Initial projections into their own source space are labeled **Published**, not
Routed. **Routed** is reserved for recorded space-to-space routes. Selecting a
system publication reveals a **System** source node with a blue arrow to the
space. If the recorded transition names an initiating agent, a separate dashed
agent → System link identifies the triggering action; it is not a direct-write
permission or a delivery. Direct agent writes retain their agent → space arrow.
Missing publisher evidence remains explicit rather than being assigned to System.

## Reading an event

Timeline and information-space events now use the same detail layout. The main
view explains the action or message, names the relevant participants, and shows
key results or reasons supplied by the scenario pack. Repeated summaries and
internal message types are removed from cards. Graph and stage explanations are
available on demand instead of repeated above every event.

**Message contents** contains the recorded message (readable field values for a
structured message). **Original and transformed versions** appears for transfers
between spaces. **Model prompt**, **Model response**, and **Structured model
output** show the recorded inputs/results when present. All start collapsed and
support Copy and Larger view. Large content is formatted only when opened; the
technical record preserves the original encoding and identifiers.

A separate, lazily loaded section shows model calls from the previous recorded
decision. Its label does not imply that the earlier call caused the selected event.
Unavailable evidence says Not recorded. Escape closes the larger view first and
returns focus to its opener; it does not dismiss the surrounding event panel.
