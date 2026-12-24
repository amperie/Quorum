# Independent clean-room scenario-pack authoring exercise

**2026-12-23, isolated Linux checkout, branch `refactor/ai-first-ux`, starting
HEAD `8ed85d69e0a9270990abb76c319811d46e94cf14`.** This is an extension-author
exercise, not a self-certified independent usability review or Phase 6 release
gate. Other agents' host changes were concurrent; the full final branch must be
tested as a frozen candidate. No commit/push by this author.

## Scope and inputs

An independent author designed and implemented **seed archive triage**, a novel
six-packet deterministic scientific fixture, using the published pack contracts,
public record/SDK interfaces, generated research-view definition, documented
CLI/storage/UI guides and the publicly linked counter starter. No implementation
source of the existing packs, host services or frontend was consulted. Public
SDK signature/module introspection was used where documentation omitted import
locations; browser selectors and HTTP evidence were discovered from the actual
application, not shared implementation. No paid calls, models, live credentials
or production files. The author wrote only:

- `tests/fixtures/cleanroom_pack/`: independent wheel metadata/entry points,
  domain rules, actor policy, recorder metrics, compatibility-aware comparison
  artifact projection, native question/context declaration, round metrics,
  readable event/actor summaries, README and minimal profile.
- `tests/test_cleanroom_pack.py`: installed-distribution/CLI/storage/browser
  regression checks.
- This report.

No framework edit, frontend component, bespoke CSS, private storage read,
scenario branch, import from other packs, or arbitrary-data renderer was needed.
The fixture's complete pre-code research/question, domain, information matrix,
layout alternatives and independently calculated oracle are in its README.
This one routine declarative extension used 0 custom frontend files. That is a
single observation, not a measured ecosystem-wide success percentage.

## Question-to-evidence trace

| Research task | Pack-owned declaration / recorded source | Independent expectation and executed check |
|---|---|---|
| Which threshold missed fewer damaged packets? | Native run primary `damaged_missed`, compatible scalar metric; versioned final comparison artifact | Standard 2; cautious 1; cautious minus standard −1. Native browser overview, Results → One repetition, and Compare selected matched. |
| What was the tradeoff? | Context `intact_isolated`, `assessed`, `loss_points` | 1 vs 2; 6/6; 7 vs 5. Browser cards and comparison rows matched. |
| Did every packet get assessed? | Opt-in other measurement `unassessed` | 0/0. Keyboard Enter opened disclosure; legitimate zero rendered. |
| Which packet was known to north at its first decision? | Frozen private `Assay` record; pack-owned compact `core.agent_view` projection | north-1, score 0, no south observation/reference label in north's view. Every actor's recorded directory view checked against external literal oracle; real browser Timeline → first Agent decision → Recorded observations for north showed packet and score, time/commit. |
| What is the pre-action cumulative missed count? | `seed_triage.cumulative_misses` round series | At 0, 1s, 2s: 0, 0, 1 (standard); API points returned matching value, time/source run/event IDs. Actual browser rendered 3/3 points. Last pre-action sample differs from final outcome, by design. |
| Where is the exact result and definition? | Native metric evidence disclosure and host bound reference | No metric-record lookup on overview; actual lazy request addressed the selected run, and exact measurement showed 2, source commit 10 and definition `damaged_missed`. |
| What if an author's declaration references a nonexistent metric? | Deliberately invalid independent provider entry point `seed_triage_bad_view` | Run and evidence intact; browser displayed recorded v1 measurements, no fabricated primary or invalid key. |
| What if run failed before completing six assessments? | Same native declaration over a backend run stopped by max_events=2 | Browser marked all five final measures unavailable with failed-run reason; did not substitute zero. |
| Does an unchanged old extension coexist? | Unmodified publicly documented counter-pack separately installed in same target/store | Old run completed, discoverable in same running application, technical evidence available without seed triage result. |
| What if provider installation disappears? | Fresh server process without external wheel target on import path | Historical run discoverable; native metric labels absent; technical evidence navigation remains. Fresh CLI validation fails on absent provider. |

## Actual executed evidence

Environment Python 3.12.16; independent Hatchling wheel installed via
`uv pip install --offline --no-deps --python <locked interpreter> --target <isolated site> tests/fixtures/cleanroom_pack`
rather than changing the shared venv. The built explorer ran real local HTTP
file store and Chromium (`/tmp/chromium`) in the same subprocess sandbox,
with desktop 1440×900 and mobile 390×844, actual login, no mocked HTTP.
Temporary screenshots/results are not Git artifacts.

Final focused execution (while other host work was in progress):
```sh
QUORUM_CHROMIUM_EXECUTABLE=/tmp/chromium .venv/bin/pytest -q tests/test_cleanroom_pack.py --basetemp=/tmp/seed-triage-test-8
# 3 passed in 27.97s, exit 0
.venv/bin/ruff check tests/fixtures/cleanroom_pack tests/test_cleanroom_pack.py
.venv/bin/mypy --strict tests/fixtures/cleanroom_pack/src/quorum_seed_triage
# both passed; exit 0
```
Evidence directory `/tmp/seed-triage-test-8/seed-triage-installed0/` contains
directory recording + disposable store, installed package, and actual
`standard.png`, `metric-evidence.png`, `round-chart.png`, `north-view.png`,
`comparison.png`, `pack-comparison.png`, `cautious-mobile.png`,
`invalid-declaration-fallback.png`, `partial-failed.png`,
`unchanged-counter.png`, `uninstalled-fallback.png`. The first
exercise recorded and exactly replayed directory standard and both backend
arms in separate CLI processes. Tests repeated both publication paths, exact
replay, malformed config (no output creation), three rejected shape/relationship
inputs, failed/partial full-window unavailable results, bad declared primary,
unchanged old counter-pack coexistence, and no-provider behavior. No model calls were
recorded; no browser JS errors were observed. Mobile width assertion passed.
The final comparison artifact was generated from actual committed state;
presentation independently rejects malformed/out-of-window/branched or
incompatible paired results. No replay status is inferred by the UI.

## Sweep A: author contract and correctness (not independent signoff)

- Architecture: only public contracts used by the wheel; trusted local
  entry-point discovery, no custom app wiring. Metrics bound to recorded scalar
  fields, not recomputed on view reads. Fixture records both accepted actions
  and two isolated frozen views per round. Program input typing checked.
- Scientific oracle: six packet score/reference-label pairs specified before
  coding. Independently asserted values and exact private inputs, not using
  production metric code as expected value. Dummy loss weights and pre-action
  series phase are clearly qualified.
- Pair integrity: complete two-arm selection, schema/version, same episode,
  code/dependency fingerprint, configuration except declared threshold/run
  identity, no branch, fresh execution, complete six measurements and actual
  artifact identifiers are required. Missing/incompatible selection emits no
  numerical treatment difference. Pair is descriptive, not field validation.
- Negative schema tests reject unknown intent, duplicate primary/context
  binding, and excessive context size. Declared nonexistent primary handled
  separately by actual server.
- Fixes: public SDK strict typing found one return typed as Any; explicit
  boolean conversion fixed and strict mypy passed. Import order corrected.
  Pack's optional comparison measurement_note populated after the UI displayed
  literal null in a valid condition. Core/host not edited by this author.

## Sweep B: installed behavior / adversarial and browser (not independent signoff)

- Real separately installed wheel, fresh run/replay CLI processes, two backend
  conditions and publication/ingestion, no installed-provider fallback.
- Browser discovery, one-repetition pack interpretation, run overview,
  keyboard disclosures, exact metric lookup, stock compare, round-series query,
  frozen agent input, mobile reflow after activity load, deliberate bad declaration,
  failed partial evidence, unchanged old counter fixture, absent provider.
- Initial browser regression retry: a 31-character disposable access token
  produced an opaque UI ValueError; changed to longer local value. Docs lacked
  a length constraint or clear diagnostic. Exploratory sessions also revealed
  separate process sandbox localhost isolation; server and browser must share
  the same test process environment.
- Existing host defects observed before concurrent fixes:
  experiment default chart selected alphabetic assessed (6/6), raw option
  names and fragmented same-fixture arm plots; generic compare exposed raw
  metric keys + structured row; non-financial pack showed "Account and
  world-state changes". Later browser run verified human-readable comparison
  rows and generic "Recorded state changes". Host changes belong to other
  agents; rerun full checks on frozen candidate.
- Still seen during the exercise: round-labeled timeline cards "Round 1 /
  Round 0 measurements" (zero-based internal sample index presented within
  one-based UI); plural unit shown as "1 packets"; unavailable declared primary
  suppresses the invalid key but offers no specific invalid-declaration reason.
  Valid v1 condition with omitted optional measurement_note displayed literal
  null. A pack supplies the note now; host should not render null. These are
  distinct product/documentation defects, not justification for bypasses.
- No independent fresh-context visual or task critique was performed by this
  author; actual images and scripted tasks are available for reviewers.

## SDK/doc gaps and explicit remaining work

1. The documented signature table calls out ActorBinding but not its module;
   introspecting public Engine signature identified `quorum.core.agents`. The
   starter itself has no bound actors. Add exact imports for all collaborator
   types. The pack is not runnable using only literal starter snippets without
   this lookup.
2. V1 `explain` contract is a convention/dictionary; comparison needs manually
   validating provenance, schema and missingness with stored Run fields. The
   public Run model signature supplied exact properties; a typed sample of an
   entire legitimate paired comparison would reduce author effort. Native
   research-view declarations specify run priority, not native experiment
   comparison intent. The supported v1 artifact explanation bridges that gap.
3. Current doc examples are directory and backend CLI commands and UI guides;
   no complete standalone external wheel + disposable backend + browser
   author test recipe or documented actual stable accessibility labels for
   those interactions. A sample with actor, round series, zero/missing and
   comparison would remove the gap. The new integration fixture is a candidate.
4. UI server token length/opaque startup failure and optional measurement-note
   behavior lacked explicit constraints. Document/use generated fixture token
   from public lifecycle command, and do not surface literal null.
5. Malformed declared primary fails closed to v1 but does not supply a specific
   user-visible diagnosis in this UI. Wrong/absent pack retains access. Exact
   source invalidation on package edit was not bypassed; no historical
   fingerprint migration was attempted.
6. NOT VERIFIED: remote storage/PostgreSQL/MinIO, critical-only archive parity
   for this exact scenario, portable administrative export/import; no actual
   assistive technology, zoom/device or independent visual/task rubric
   completion; no separately reviewed specialized renderer. A specialized
   renderer would be needless for this small scalar question; the general
   extension-registration acceptance needs independent evidence elsewhere.
7. The ordinary external author path succeeded with no host edits by this
   author; docs improvements and a second fresh-context author exercise
   without hints remain needed to close the full clean-room phase gate.
   No phase or integrated release approval claimed.

**Disposition:** the fixture is runnable/testable and provides credible
routine native declarative extension evidence; the entire Phase 6/final
acceptance gate is not established by this one exercise.
