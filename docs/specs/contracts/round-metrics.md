# Pack-owned round metrics

Packs may implement `ScenarioPlugin.round_metrics(state, views, time_us,
round_index, config) -> tuple[RoundMetric, ...]`. The default returns an empty
tuple. Normal runner construction installs this hook; no pack names are known
to the engine, storage service, or chart renderer.

The hook runs once per decision tick after policies have proposed actions and
before those actions execute. Its state and agent views are defensive copies.
It must be deterministic and perform no I/O, model calls, or state mutation.
Use each agent's delivered view when measuring what that agent knew; world
state is researcher evidence and does not establish agent knowledge.

For information-space measurements, distinguish source creation, projected
availability, actual delivery, and inclusion in the model prompt. Use delivered
`SpaceItem` evidence for actor-level availability; a space's reader list alone
does not establish receipt. State explicitly whether duplicate routed projections
count as separate exposures or one underlying fact. Do not invent zero for absent
or unobserved information, or call a reported belief an objective fact.

Round metrics are researcher evidence, not an automatic agent feedback channel.
If a metric should influence behavior, the pack must separately publish an
authorized payload through a declared information space and delivery schedule.
Do not feed privileged world-state metrics into a public/private summary without
an explicit disclosure contract. Compare treatments using the same measurement
definition while recording differences in their space topology and delivery rules.

Each `RoundMetric` supplies a stable key, label, units, description, explanation,
metric version, optional participant, value, and optional expected lower/upper
bounds. Both bounds must be present or absent. Bounds are inclusive and may
change per round. A missing value requires a nonempty missing reason. Nonfinite
values, reversed ranges, duplicate keys, and batches above 1,000 entries are
rejected. Use a distinct key per participant. Keys and definitions must remain
stable across a series; change the version when the scientific meaning changes.

```python
from quorum.core.metrics import RoundMetric

def round_metrics(self, state, views, time_us, round_index, config):
    return (RoundMetric(
        key="example.queue_length", label="Queue length", units="items",
        value=len(state.queue), expected_low=0, expected_high=10,
        description="Configured queue operating range; not a statistical interval.",
        explanation="Queue size measured before this round's actions execute.",
    ),)
```

The framework records a `core.round_metrics` event in the same commit as the
decision. Metric-hook failure fails that transition without publishing a partial
decision. The event is part of normal recording and deterministic replay.
Inspection reads persisted samples; it never calls the hook or recalculates old
measurements. Old runs are not backfilled.

`GET /api/v1/runs/{run_id}/views` discovers these series automatically.
`GET /api/v1/runs/{run_id}/metric-series` returns the existing v1 format for legacy
series and `quorum.metric-series.v2` for recorded round metrics. V2 points contain
time, round, value, bounds, explanation, missing reason, status, source run,
commit, and the recorded event ID. The same pinned read-view rules apply, including
ancestor checkpoint cutoffs. Series descriptions include the recorded code
fingerprint; incompatible definitions cannot be overlaid.

Charts show expected bands, out-of-range markers, and separate missing markers.
Selecting a point reads its exact recorded value and explanation. **Open recorded
round** navigates to the measurement event and its decision, agent views, and
world/space evidence. Missing readings break the actual-value line. Shaded ranges
connect the bounds at sampled times; they are not inferred confidence intervals.
Chart reduction retains missing and out-of-range points plus endpoints. If these
alone exceed the point budget, narrow the chart range instead of silently dropping
significant evidence. All original samples remain in the recorded events.

The market pack currently reports market-information age for each agent, in
seconds, with an expected freshness range of zero to one configured market
sampling interval. This is explicitly a freshness benchmark, not proof of a policy
violation. All calculations and benchmark choices live in the market pack.
Existing final-run metric definitions also use pack-declared units/version when
available. Round metrics are series, not automatically aggregated final outcomes.

## Implementation and validation phases

1. Contract and recording: two sweeps covered schema/missingness validation and
   atomic, deterministic decision recording. Focused engine tests pass.
2. Pack and query integration: two sweeps covered persisted-only reads, metadata,
   evidence links, missing points, point budgets, and exact replay. Generic custom
   metrics and market freshness measurements have separate tests.
3. UI: two sweeps cover units/ranges, missing-value gaps, definition compatibility,
   keyboard selection, mobile layout, and navigation to recorded evidence.
   End-to-end tests include both market and non-market chart flows and the existing
   engine lifecycle, replay, export/import, and cleanup checks.

Validation on 2026-11-28: the phase-3 browser/service gate passed 40 tests;
the end-to-end gate passed 20 (one remote-backend test skipped, six deselected);
the engine/replay/HTTP regression gate passed 32 (five remote variants deselected).
Ten legacy inspection tests passed separately. Ruff and mypy passed. The mobile
chart screenshot was visually inspected. PostgreSQL/MinIO was not exercised.
Final focused checks passed 14 metric tests and both chart browser flows. The
browser flows were rerun in a fresh process after local HTTP fixture startup
timeouts; the isolated rerun passed. Prior uncommitted login/navigation and table
timestamp changes were preserved.
