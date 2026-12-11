# Scenario-owned presentation

The [outcome and communication presentation API](../../outcome-presentation.md)
defines pack-owned result tables, readable message summaries, and the separate
Final state details section used by the shared UI.

## Framework runtime and space metadata

`EventSummary.space_details` carries recorded space IDs, authored descriptions,
and advertised capabilities. Shared UI renderers show these as plain text; actual
transformations remain separate evidence. Framework `core.tool_call` and
`core.agent_turn` events receive common summaries, with simulation-tool proposals
explicitly distinguished from execution.

Interaction model evidence includes system instructions, user input, history,
raw response, and structured output. The shared timeline orders calls by recorded
sequence and labels `AgentStep` tool/final outputs before delegating domain final
interpretation to the pack. Packs need not duplicate these services. Historical
runs have only their original evidence; do not invent missing metadata.
See [runtime evidence](../../agent-runtime.md#evidence-and-replay).

Current pack/renderer contract, reviewed 2026-11-28. Start with the
[AI pack-authoring specification](creating-a-pack.md) for execution, registration,
recording and acceptance. This document specifies presentation data, not an
additional simulation API. The Python metadata models are validated; the
`explain()` dictionary is currently a convention consumed by the frontend, not
a fully validated Pydantic response schema. Pack tests must check its full shape.

The shared explorer owns navigation, run status, simulation clocks, evidence
boundaries, downloads, lazy loading and safe rendering. Scenario plugins own
scientific meaning. Never add a scenario-name branch to browser code to interpret
a metric or decode domain state.

## Optional plugin hooks

For declared artifact-backed tabs and build-time specialized viewers, see the
[panel wire contract](cooperative-extensions.md#panel-wire-contract). This optional
ScenarioPresentation.panels interface is available to every pack, not just
cooperative tasks. Existing packs need no changes when they do not declare panels.

For measurements computed during execution, see [Pack-owned round metrics](round-metrics.md).
The optional `round_metrics()` hook records values, expected ranges, missingness,
and explanations at decision boundaries. These are stored measurements, separate
from the read-only presentation hooks below.

### Run-specific summary metrics

A pack may implement `applicable_metrics(config) -> set[str]` to select keys from
its `presentation().metrics` for each recorded run. The hook is pure and uses the
run configuration, not whether a metric happens to have a value. Omit the hook
to keep all declared metrics; return an empty set to show no outcome tiles.
The same selection applies to run-list headline metrics. Mixed-mode comparisons
select independently per run. The shared service and browser contain no market
mode checks.

Inapplicable metrics are omitted. Applicable metrics without usable evidence stay
visible with a reason: run not completed, ingestion pending, no measurement,
duplicate measurements, missing/incompatible definition, mismatched scope,
parameters or horizon, a recorded missing reason, or a nonnumeric/nonfinite value.
Zero and negative measurements remain valid. Missing evidence never becomes zero.

### Agent comparison charts

Packs opt into agent overlays through `series(config)` descriptions. Set
`MetricDescription.participant` to the actor ID, `comparison_group` to the shared
metric identity, and `comparison_label` to its human-readable name. Each actor
still has a unique series key. The Charts view groups these declarations, draws
one line per agent, and provides individual toggles and show/hide-all controls.
Units, versions and descriptions must agree within an overlay. The shared time
window applies; hidden agents do not change the underlying measurements.

For existing round metrics, declare the same key in `series(config)` to add group
metadata; stored round measurements retain precedence. Alternatively, set
`MetricDescription.artifact` to a run-owned JSON artifact's logical name. The
framework reads that artifact through the captured read view and passes its JSON
to the pack's pure `series_points(data, key)` decoder, rather than supplying the
engine snapshot. Return strictly increasing `{time_us, value}` points. This uses
the existing bounded series API, sampling and exact-point inspection. Missing
artifacts remain unavailable; the framework never runs simulations or backfills
on a chart request.

Metric calculations, benchmarks, labels, units, versions, artifact generation and
offline backfills belong to the pack. Framework code only loads declared evidence
and renders compatible series. Never infer domain meaning from key prefixes or
add market-specific calculations to the chart renderer.

`ScenarioPlugin.presentation()` returns a `ScenarioPresentation` or `None`.
The data-only Pydantic contract is in `quorum.core.presentation`. It identifies
supported recorded `scenario_versions`, the title/question, condition labels and
descriptions, scalar metric descriptions (key, units, scope, meaning and expected
metric-definition version), event labels and an optional summary artifact name.
Condition and metric keys must be unique. All prose is rendered as text, never HTML.

For example, the toy pack declares account balances in **toy units**; the market
pack declares traded quantity in **shares**. The explorer does not guess units or
scientific importance from `balance_a`, `total_cash`, or another raw field name.
Undeclared metrics remain inspectable in Technical evidence.

The run workspace keeps shared time and event filters above stable Overview,
Timeline & decisions, Charts, Outcomes, and Technical evidence views. The time
window applies to charts and event summaries. Participant/cohort/category/space
filters apply to event summaries, agent counts and outcome rows, not to aggregate
recorded series or full-run metrics/files. These scopes are stated in the UI.

Additional optional pack metadata (all defaults retain generic behavior):

- `ScenarioPresentation.featured_series`: recorded series keys to show as
  separate charts when charts are opened. Only available keys are rendered.
- `analysis_label` and `dimension_label`: outcome-tab and subject-filter labels.
- `EventSummary.analysis`: include this recorded event in the outcome table.
  Table columns come from the pack's plain-text `fields`; no event-name inference.
- `EventSummary.dimension`: subject-filter value, e.g. an instrument or sensor.
  The HTTP `symbol` parameter is retained for compatibility but matches this
  generic projection; shared services no longer decode domain payload fields.
- `EventSummary.task_round`: optional label marking the start of a task round.
  Emit it only on the accepted domain event that starts the round, not on message
  copies. The shared run explorer groups events from that boundary until the next
  declared round. Packs without it simply omit task-round grouping.
- `EventSummary.attention_value` with the presentation's optional
  `attention_change_percent` and `attention_label`: compare successive declared
  integer values per dimension within the selected window. The pack owns the
  threshold and meaning; absent metadata produces no domain alert.

The market pack selects trade executions for its Executed trades tab. A proposed
order is not a fill, and execution does not establish settlement. The agent table
adds sortable category counts and first/last recorded activity in the selected
window; it does not infer profit, holdings, or agent knowledge from event counts.

`ScenarioPlugin.explain(records)` optionally interprets the named summary
artifact. Each input contains the pinned run, parsed recorded metrics, source
artifact ID and known parentage. This must be a pure read-only transformation:
no engine construction, execution, replay, provider calls or storage writes.
E1's implementation lives in `quorum.experiments.e1.presentation`; its primary
window, reference price, eligibility rules and paired comparisons are defined
there, alongside its scientific evaluator. Unknown/mixed execution and missing
runtime provenance cannot establish a paired scientific comparison.

An explanation supplies `outcomes`, keyed by run ID. Each card has a label,
value (or null), units, scope, description, optional unavailability reason and
`artifact_id` or `metric_id` provenance. Comparative explanations additionally
supply labeled conditions, named treatment/baseline pairs, signed differences,
statements, metric meaning, completeness and limitations. The existing E1
implementation documents that full payload shape. A pack without comparative
interpretation can still supply scalar descriptions; the service checks unique
metric binding, namespace/name/version, completion and finite numeric values.
The descriptor also declares `scope_json`, `parameters_json` and `horizon_json`
(defaulting to empty objects); results must match these exactly. A differently
scoped metric is not silently presented as the declared whole-run outcome.

`ScenarioPlugin.series(config)` declares snapshot-backed series without reading
snapshots. It returns metric descriptions identifying keys, labels, units and
scope. `series_points(snapshot, key)` decodes a requested series from an actual
recording, returning ordered `{time_us, value}` points, or `None` for an unsupported
codec. The framework verifies finite numbers, strictly increasing timestamps,
range/point budgets and source provenance. Explicitly bound series artifacts take
precedence over snapshot-derived series of the same name.

The market pack owns price/volume decoding and currency labels. E1 explicitly
delegates its nested market state to that decoder. The shared service knows
neither the market codec nor E1's nested state layout. A chart menu uses declared
configuration; selecting a series is the action that reads its recorded snapshot.

## Compatibility and limits

Installed presentation describes supported recorded versions; it is not evidence
that an old run used today's code. Unsupported/missing plugins or versions retain
generic run/evidence views and suppress scenario interpretation. Missing data
remain unavailable. A completed run is not automatically a valid scientific
measurement; a single-condition result is not a treatment effect. Cross-run
comparisons must validate the pairing and scientific prerequisites in their pack.

No interpretation invents agent intent, an intermediate snapshot, a branch, or a
successful replay. Actual parent/checkpoint relationships remain distinct from
experimental conditions. Presentation/series hooks are optional, so existing
third-party scenario plugins continue to execute without implementing them.

## Complete metadata fields

`Description`, `MetricDescription` and `ScenarioPresentation` come from
`quorum.core.presentation`. They forbid extra fields and use frozen Pydantic
models. Do not mutate nested containers after returning them.

| Model | Required fields | Optional/default fields |
|---|---|---|
| `Description` | `key: str`, `label: str`, `description: str` | None |
| `MetricDescription` | All Description fields, `units: str`, `scope: str` | `metric_version='1'`; `scope_json={}`, `parameters_json={}`, `horizon_json={}` |
| `ScenarioPresentation` | `title: str`, `question: str` | `schema_version=1`, `scenario_versions=('1',)`, `conditions=()`, `metrics=()`, `event_labels={}`, `summary_artifact=None` |

`conditions` is a tuple of `Description`; keys match stored `Run.arm`. `metrics`
is a tuple of `MetricDescription`; keys match stored `MetricResult.metric_key`.
The order supplied is the card order. `event_labels` maps exact recorded event
types to text. Unknown event kinds retain their original names. Labels cannot
change the event payload or authorize an observer. `summary_artifact` is one
logical filename, not an absolute path, URL or storage object key.

The service checks installed metadata against stored `Experiment.scenario_version`
and the selected runs' `config_json.scenario`. Missing/incompatible metadata
suppresses pack interpretation. It does not prove the installed pack matches the
recording's source fingerprint; scientific comparisons must verify provenance.

### Minimal scalar presentation

The following method belongs in a plugin whose metrics record actually has a
top-level numeric `completed_jobs` field:

```python
from quorum.core.presentation import Description, MetricDescription, ScenarioPresentation

def presentation(self) -> ScenarioPresentation:
    return ScenarioPresentation(
        title="How much work was completed?",
        question="Inspect completed work within the recorded horizon.",
        conditions=(Description(key="default", label="Standard processing",
                                description="The configured processing policy."),),
        metrics=(MetricDescription(
            key="completed_jobs", label="Completed jobs", units="jobs",
            scope="Full recorded run", description="Jobs completed before the simulation end."
        ),),
        event_labels={"jobs.completed": "Job completed"},
    )
```

This needs no `explain()` implementation. The service requires a completed,
published run, exactly one matching metric, a finite numeric value excluding
booleans, matching definition namespace/name/version, and exact result
scope/parameters/horizon metadata. A zero remains zero; unavailable values retain
their reason. The descriptor is a label contract, not a numerical transformation.
The generic service does not compare the stored definition's units to the label;
the pack must ensure the label and value units are actually consistent.

## Explanation input and output

The service calls `explain(records)` when a compatible presentation declares a
summary artifact and the selected run list is nonempty. Each input is:

```text
{
  run: <stored Run dictionary, plus _has_parent: bool>,
  metrics: <parsed JSON from summary_artifact, or null if absent>,
  artifact_id: <actual source artifact ID, or null>
}
```

Input may contain one run, an incomplete experiment, duplicates by condition,
failed runs or unsupported artifact schemas. The service provides a pinned view,
not scientific eligibility. Validate types, versions, status, measurement windows,
errors, config, pairing, source/runtime identity and branches as needed. It is
an integrity error if JSON bytes are malformed; valid JSON with an unsupported
scientific schema should produce an explained unavailable result. Never fabricate
an artifact ID or use a run not supplied in `records`.

An outcome card in `outcomes[run_id]` has these fields:

| Field | Meaning |
|---|---|
| `label` | Short metric name |
| `value` | Finite number or `None`; large exact integers may be stringified by the HTTP layer |
| `units` | Units of the returned value, after any explicit pack calculation |
| `scope` | Measurement population/window, understandable to a reader |
| `description` | What the value means and how to interpret it |
| `reason` | Optional unavailability explanation; supply when value is `None` |
| `artifact_id` or `metric_id` | Actual source evidence identifier; the current card points readers to Technical evidence |

For per-run cards without a scientific comparison, return:

```python
return {
    "supported": False,
    "reason": "This pack defines run outcomes but no paired comparison.",
    "outcomes": outcomes,
}
```

`supported` refers to the comparative experiment layout, not whether cards work.
Returning `None` uses the generic fallback. If `presentation.metrics` is nonempty,
the service's scalar outcomes replace `explain()` outcomes for each selected run;
they are not merged card by card. Choose scalar declarations or artifact-driven
cards deliberately, rather than expecting both lists to append automatically.

For `supported=True`, supply the complete comparative payload below. Arrays may
be empty where appropriate, but all named top-level fields must exist. Supply at
least one limitation; use `delta=None` and an explanation when a pair is invalid.

| Field | Shape and use |
|---|---|
| `outcomes` | Run ID -> list of cards above, including each selected run as appropriate |
| `conditions` | Ordered list: `arm`, `label`, `description`, `run_id` (nullable), `status`, `available: bool`, `value` (nullable number), `reason` (nullable text), `artifact_id` (nullable), optional `measurement_note` |
| `pairs` | Ordered list: `key`, `label`, `treatment` and `baseline` arm keys, `delta` (nullable number), `reason` (nullable text), `statement` |
| `metric_title`, `metric`, `metric_units`, `metric_note` | Name, definition, units and interpretation of the one primary measure charted across conditions |
| `comparison_description` | Explain delta direction and units, e.g. treatment minus baseline; renderer does not calculate deltas |
| `completion_label` | Pack-calculated completeness description with its denominator |
| `execution_modes` | List of recorded mode strings; E1 uses `none`, `fake`, `live`, `mixed`, `not_dispatched`, `unknown` |
| `execution_note` | Explain mode limitations; shown if any mode differs from `live` |
| `limitations` | Nonempty list of evidence/scientific limitations; first appears with the headline |
| `replay` | Explicit replay-evidence statement; do not infer success from completed execution |

The service supplies `presentation`, `runs`, `title` and `question`; the latter
two come from metadata. Additional pack fields can exist but are not automatically
rendered. No confidence interval, statistical significance or causal effect is
computed by the browser. The headline uses the first two pair statements; the
three leading pair deltas get cards. All conditions get rows. Negative condition
values retain their numbers but suppress the nonnegative bar display. Tailor
ordering and prose to this fixed layout; do not claim arbitrary chart support.

## Chart data contract

`series(config)` receives the stored run configuration dictionary. Use it only to
declare `MetricDescription` objects, without artifact I/O, engine construction or
provider calls. Every key must be unique and every unit accurate. A compatible
`presentation()` is required for snapshot-backed series discovery. An explicit
unique stored series binding takes precedence over a declaration of the same key.

`series_points(snapshot, key)` receives parsed **codec-encoded engine snapshot
JSON**, not a decoded state object or arbitrary export. For a normal engine,
domain state begins at `snapshot['fields']['state']`. A record is encoded as
`{type: '<module>.<class>', version: <integer>, fields: {...}}`; tuples use
`{tuple: [...]}`. Wrapper scenarios must explicitly locate their nested state.
Validate the exact codec type/version, then return:

```json
[{"time_us": 0, "value": 3}, {"time_us": 1000000, "value": 5}]
```

Each point has exactly `time_us` and `value`. Time is a nonnegative integer in
microseconds, strictly increasing with no duplicate timestamps. Value is an int
or finite float, not a boolean/string/null. Use `[]` for an empty known series,
`None` for an unsupported snapshot codec, and `ValueError` for corrupt expected
data. Define sample phase/aggregation in the pack if multiple values occur at
one time; do not silently discard conflicting samples. The service selects the
latest pinned engine snapshot and adds its artifact/commit provenance, filters
the requested interval, and bounds returned points. An exact request beyond its
point budget is rejected rather than silently sampled.

Alternatively, an application recording adapter may bind a JSON artifact to
`MetricResult.series_artifact_id`, with payload:

```json
{"codec":"quorum.metric-series.v1","points":[{"time_us":0,"value":3}]}
```

This requires an actual metric definition/result and same-run committed artifact
through `StorageBackend`; the ordinary plugin exporter does not create that
binding. Snapshot declarations are the existing plugin-only customization path.
Neither path synthesizes missing intermediate samples or replays on a UI read.

## Required UI validation for a new pack

Run tests through the actual plugin, recording service and summary/series service,
not only a mocked response. Check fallback for missing/unknown versions; zero,
negative and missing values; incompatible scope/definition; artifact schema errors;
paired eligibility; source IDs; nested snapshot decoding; absent/invalid samples;
and existing plugin compatibility. In browser checks verify the overview loads only
its summary, compact state comparison and one bounded timeline page; charts and
file inventories load only when selected, repeated tabs reuse
pinned data, pages stay bounded, and stale views fail visibly. Relevant examples:
[presentation tests](../../../tests/test_presentation.py),
[summary API tests](../../../tests/test_story_api.py),
[inspection tests](../../../tests/test_inspection.py), and
[browser tests](../../../tests/test_explorer_browser.py).

## Vertical timeline and state comparisons

`event_summary(kind, payload, config)` returns an optional `EventSummary`. The pack
owns the human title, formatted fields, items and observation sections. Optional
metadata controls the generic timeline:

| Field | Meaning |
| --- | --- |
| `category` | Pack-defined activity filter, default `Other` |
| `participants` | Involved participant names; not a statement of knowledge |
| `scope`, `space` | Visibility description and information-space filter |
| `routine` | Hide repetitive, non-analytical records by default; users can restore them |
| `group` | Recorded relationship key, used only within the same source run and commit |
| `priority` | Choose the headline within a group; higher values win |

Keep internal linking identifiers in `group` or raw evidence, not visible fields.
Unknown events remain accessible. A group does not establish causality: the detail
panel identifies the exact committed transition and labels previous-decision
navigation as temporal. Information publication and receipt are separate records.
Framework envelopes supply only generic engine semantics; scenario meaning,
money conversion, domain event categories and useful field selection belong here.

The activity service applies these projections before filtering and pagination.
It returns complete range-wide filter choices and counts, using a pinned view
and checkpoint-clipped ancestor history. Read budgets fail explicitly, never as
partial counts. Delivery headlines reuse a publication's pack-defined title and
recorded recipients. Successful delivery inherits its publication's `routine`
flag; skipped/held deliveries stay visible. This does not infer message meaning
or cause. Main run charts reuse the same generic series renderer as comparisons.

`state_facts(snapshot, config) -> list[StateFact]` optionally projects a codec-encoded
engine snapshot or agent view into comparable facts. Each fact has a stable `key`,
human `label`, formatted string `value` and optional participant `subject`. Keys
must be unique within the projection and stable across observations; they are not
shown in the UI. Return `[]` for unsupported versions. Wrapper packs must unwrap
their own snapshots. All hooks must be pure: no simulation replay or model calls.

The overview compares initial and latest recorded snapshots. Agent inspection
compares recorded agent views, never substitutes world state for agent knowledge,
and reports observation time. Missing facts remain unavailable, not zero. The
market and toy-transfer packs demonstrate separate domain projections using the
same renderer. See `tests/test_timeline.py` and `tests/test_activity_browser.py`.

## Information spaces and claims about agent knowledge

Present source publication, queued projection, delivery, and decision input as
distinct stages. An actor listed in `participants`, a space reader list, or a
timeline filter has not necessarily received that information. Derive claims
about availability from recorded deliveries/views and claims about model exposure
from the recorded request. Neither proves comprehension or belief.

Preserve the distinction between a safe `SpaceItem` and researcher-only source/
route lineage. The researcher UI may inspect originals, but an agent-view panel
must use that agent's recorded projection, including redaction and visible time.
Do not fill missing fields from the world snapshot or another agent's view.
`scope` and `space` labels describe evidence; they are not access enforcement.

For future memory panels, distinguish system facts, delivered summaries, and
agent-written notes; show the versions used for the decision. Do not imply the
[memory proposal](../proposals/agent-memory.md) is implemented. New presentation
acceptance should include two readers with different delays/redactions, a held
item, a nonmember, and an attempted write rejection. Verify that filters and
grouped headlines do not turn publication into a claim of receipt.

## Pack-owned run summaries

Optional summary record hooks and renderer dispatch are described in
[Market trading summary](../../market-run-summary.md). The framework loads bounded,
pinned critical records; packs own their accounting, labels, and specialized UI.
