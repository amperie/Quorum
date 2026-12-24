# Phase 6: independent second clean-room authoring exercise

**Status:** external pack authored from published contracts and executed without
host edits. This is a second authoring context, not an independent UX critic sign-off.
Branch `refactor/ai-first-ux`, HEAD `b592d8621433ced036286db49c80d0ee0433c6fe`,
dirty concurrent refactor candidate. Only files under
`tests/fixtures/cleanroom_repeat/`, `tests/test_cleanroom_repeat.py`, and this
report were authored by this exercise. No framework, UI, registry, bundled pack,
prior fixture or prior acceptance implementation was inspected or edited. Read
the supplied authoring/presentation/round-metric contracts, proposal, plan and
public counter example; inspected public SDK signatures, not implementation.
No deployment, network provider, model, main-branch or commit changes.

## Independent design and oracle

See the [pack design written before implementation](../../tests/fixtures/cleanroom_repeat/README.md).
Different domain: finite service queue, one scripted actor, authenticated positive
bounded batch actions, private direct decision observation. Two ticks at simulated
0 and 10 µs; latency 1 µs; run ends 19 µs; all five jobs ready at start.
Independent arithmetic, not derived using the pack:

| Case | Observations at 0,10 µs | Executions at 1,11 µs | Final completed/waiting/batches |
|---|---|---|---|
| Capacity 1 | 5,4 | 1,1 | 2 / 3 / 2 |
| Capacity 3 | 5,2 | 3,2 | 5 / 0 / 2 |
| Zero jobs | 0,0 | no actions | 0 / 0 / 0 |

Expected capacity-3 minus capacity-1 difference: +3 jobs. No inference about
statistical significance, real throughput or agent cognition. The native
question, primary metric, context and limitation use ordinary declarative
`ViewDefinition` and `ScenarioPresentation`. No additional renderer, endpoint,
store adapter, frontend code or arbitrary executable payload. The round metric
uses the recorded actor perspective at the decision boundary.

## Evidence and authoring path

- Standalone wheel install using the documented local `uv pip install --offline
  --no-deps --python .venv/bin/python --target <disposable-site> <pack>`
  command; no mutation of root environment. Also installed the unchanged counter
  example in the automated target to check coexistence.
- Manual CLI validate, directory run and fresh replay succeeded: final hash
  `52c398a413d99bc6265ccb21a87ac8b9a3bfed48d6bf838de4d6ef5780839e6f`
  (first pack revision, before readable event summaries). Final metric fields
  were 5 completed jobs, 0 waiting, 2 batches. Raw events showed exact frozen
  private views and execution timing; round samples 5 and 2. Automated test
  additionally rejects corrupted recorded metrics, invalid capacity before
  output creation, unauthorized action/actor and strict boolean count.
- Manual file storage `store experiment --seeds 31:33` returned four completed
  recorded runs, with matching seeds 31 and 32; comparator for seed 31 showed
  5 vs 2 with correct signed -3 jobs when triple was baseline. Backend replay
  verified one run manually; automated test replays all four.
- Actual built app, real discovery/token sign-in, no API mocks. Verified
  primary 5 jobs and context 0 jobs / 2 batches, limitation, metric disclosure
  and lazy network request, exact metric value 5 / definition completed_jobs /
  commit 5. Timeline decision at t=10 µs showed specifically the recorded private
  worker view waiting=2 and capacity=3, public=0/private=1, distinct from final
  world waiting=0. Comparison used matched seed and explicit baseline reversal.
  Reload and switching runs changed displayed primary to 2 jobs.
- `ruff check tests/fixtures/cleanroom_repeat tests/test_cleanroom_repeat.py` and
  `mypy --strict tests/fixtures/cleanroom_repeat/src/quorum_queue_repeat` pass.

## Separate review passes and practical gaps

A — contract/science review: manually checked conservation and batch bounds,
strict configuration, only actor-authorized actions, exact definition and
measurement scope, observations versus final state, no external imports except
documented SDK/Pydantic. The two seeds are deterministic repetitions, not
independent experimental evidence. The simple generic comparison table is
descriptive only; no pack scientific artifact interpretation was needed or
implemented. Initial timeline used raw event identifiers despite `event_labels`;
the documented `event_summary` hook fixed this in the pack alone. This is a
discoverability/documentation detail: `event_labels` is not sufficient to obtain
a human title in every timeline.

B — actual integration/adversarial review: directory corrupted metric fails
replay; invalid capacity fails validation; actual paired backend and browser
round-trip; tests deliberately reject bad actors/jobs and undeclared v2 metric.
Initial test harness issues, not app bugs: exact time appeared twice (one hidden);
used visible observation detail, not an ambiguous text selector. Strict Record
validated boolean at construction, which is earlier than domain validation;
corrected the test to assert rejection at the appropriate boundary. One mobile
navigation attempt matched a destructive button by an overly broad regex; dialog
intercepted it and no destructive action was confirmed. Changed test to exact
run-name prefix, not delete-button substring. No generic changes.

Authoring recipe refinements: CLI help notes seed range end exclusive; 31:32 is
one seed and 31:33 is two. CSP correctly blocks inline Playwright
`add_script_tag` axe injection. Use test-only `page.evaluate(pinned_axe_source)`
(no CSP change). Real lazy exact lookup is filtered run metrics request followed
by metric-definitions lookup; there is no dedicated metric-evidence route.
No undocumented host modification or bypass needed.

**Limitations and approval:** isolated Linux file backend only; no PostgreSQL,
MinIO, live provider, remote services, large-scale queue, multi-actor space
routing, archival policy, failure/pending state injection, statistical claim,
screen reader, independent human/critic, or full phase regression approval. This
fixture is a routine declaration-level extension, not a test of specialized
renderer registration. The host working tree is concurrent and exact final SHA
not frozen; final acceptance must rerun complete candidate checks. Do not interpret
this author report as independent usability or WCAG certification.

## Final focused rerun and verdict

Command `.venv/bin/pytest -q -s tests/test_cleanroom_repeat.py`: **3 passed in
36.71 seconds**, exit 0, after fixing the test locators/injection described above.
Final tests assert four completed runs and all four store replay result hashes,
correct independently calculated raw directory observations/executions/round
samples, zero-job run, real matched seed comparison and baseline swap, explicit
scope and exact metric definition/commit/value, laziness, run switching/reload,
keyboard disclosure, and 390/320 CSS pixel width without document overflow.
Axe-core (pinned local installed version) found zero reported violations on both
narrow overview scans; not a complete accessibility audit, and other browser
states were not axe-scanned in this exercise. The unmodified legacy counter
distribution was installed, executed and listed alongside this pack.

The undeclared-primary test confirmed the actual HTTP `research_views` response
contains no invented metric and all three verified declared legacy scalar
measurements have advanced/on-demand priority. The browser presents
“All other measurements (3)” and the original value 5 jobs remains readable.
A server restart **without the external distribution import path** preserves
generic Technical evidence access, suppresses the domain question and semantic
answer region. These two independent fallback modes passed.

Evidence retained outside the repository in
`/tmp/queue-repeat-final-evidence/`: `pytest.log`,
`overview-desktop.png`, `metric-evidence.png`, `observation.png`,
`comparison.png`, `overview-320.png`, `overview-390.png`,
`axe-320.json`, `axe-390.json`, `invalid-fallback.png` and
`uninstalled-fallback.png`. The 320px overview screenshot was visually reviewed:
the numeric answer and meaning fit, context cards stack; breadcrumb, horizontal
tab strip and table have narrow local viewport clipping/scrolling, not page-wide
overflow. The timeline full-page capture shows sticky navigation over some
content while scrolled; the accessible observation and exact text assertions
passed. This author has not independently verified the ease of navigating those
locally scrolling regions with keyboard-only or touch, nor performed a separate
timed task critic pass. No unconditional UX acceptance.

Ordinary authoring result: **PASS for this declarative external extension exercise
and its focused validations**. Phase-wide and release acceptance remain blocked on
the independent critics, broader matrix and final candidate gates listed in the plan.
