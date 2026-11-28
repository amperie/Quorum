# Interpretable experiment UI

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Implementation gates: each phase receives two separate review passes and tests
before the next phase starts. The existing mockup is illustrative only.

1. Evidence-backed E1 summary service: pinned reads, strict validity and pairing,
   deterministic descriptions, metric provenance, incomplete/unsupported fallback.
2. Experiment-first UI: per-seed explanations, named conditions and baselines,
   actual metrics and evidence links; preserve generic run inspection.
3. Timeline and integration: aligned condition lanes, recorded event selection,
   actual lineage distinct from paired arms, browser/API regression coverage.

No generated scientific narrative or inferred agent intentions. No inferred replay
success, reconstructed intermediate snapshots, execution resume or new branching.
Summaries describe one selected paired seed, not a multi-seed population effect.

## Phase 1 gate

Sweep 1 covered signs/zero, missing windows, unknown errors, duplicate conditions,
and paired configuration checks. Sweep 2 covered recorded metric provenance,
scenario identity, authentication, outside-view IDs and stale revision rejection.
Added explicit rejection of mixed/undispatched model execution and invalid full
horizons. 28 pure/service/API tests passed on the file backend; remote integration
remains in phase 3. Ruff and mypy passed. No LLM or simulation is called by reads.

## Phase 2 gate

Sweep 1 covered actual-value rendering, missing conditions, unavailable replay
verification, generic-scenario fallback and safe text rendering. Sweep 2 covered
selection races, independent discovery filters, and stale evidence. Fixed summary
links to reuse their pinned read view, and hide old summaries during navigation.
Seven file-backend browser cases passed, including actual stored metrics and stale
download rejection. Remote/browser integration follows in phase 3.

## Phase 3 gate

Sweep 1 traced lineage edges, checkpoint times, inherited-prefix clipping,
event selection and exact source-commit inspection. Added a browser fixture with
a real parent checkpoint, a child and a later parent event; the later event must
not appear in the child's inherited history. The file-browser case passed.

Sweep 2 reviewed scientific claim boundaries and malformed inputs across the
combined UI/API flow. Branched runs cannot produce ordinary paired-condition
claims; runtime differences, malformed model budgets, unknown execution modes
and oversized numeric values suppress comparisons. Added regression cases and
real full-window scripted E1 execution-to-summary tests on both storage backends.
Timelines render bounded event pages and evidence payloads, preserve generic
scenario inspection, and distinguish actual lineage from paired conditions.

Final integration command (no paid providers):

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/test_story.py tests/test_story_api.py tests/test_explorer_browser.py tests/test_inspection.py tests/test_explorer_http.py --basetemp=data/test-interpretable-ui --junitxml=data/interpretable-ui-tests.xml -q
```

This run completed with 76 passed and two failures in the new real-E1 fixture
(423.85 seconds). The fixture omitted the arm argument to `EngineRuns.execute`,
which defaults to `default`; production experiment runners supply the condition.
Corrected the fixture to supply its configured arm, preserving conservative
summary behavior. All 16 browser cases passed on file and PostgreSQL/MinIO.
Two additional file-browser checks passed after adding mobile layout assertions
and waiting for both timeline lanes before capturing the screenshot. Desktop and
mobile screenshots were visually reviewed. Ruff and mypy (99 files) passed.

Final corrected E1 plus summary/timeline browser rerun: 6 passed in 200.98 seconds
on both backends, with all 13 migration checks passing. This includes the updated
mobile assertions. No runtime changes were needed after the integration run.
Both disposable service harnesses exited and cleaned their services. The combined
78-case scope is covered by the initial run and corrected targeted rerun; this
was not a full-project or paid live-provider acceptance run.
