# Scenario-owned presentation

The shared explorer owns navigation, run status, simulation clocks, evidence
boundaries, downloads, lazy loading and safe rendering. Scenario plugins own
scientific meaning. Never add a scenario-name branch to browser code to interpret
a metric or decode domain state.

## Optional plugin hooks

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
