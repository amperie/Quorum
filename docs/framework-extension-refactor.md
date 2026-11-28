# Generic framework extension refactor

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

## Acceptance gate

- Framework/CLI/runner import no pack or example implementation and make no domain-specific dispatch decisions.
- Installed packs implement explicit interfaces/base classes, discovered by entry points without framework edits.
- Pack-owned validation, defaults, policies, artifacts, experiment arms, reports and analyses retain existing behavior.
- Scheduler substitution has an explicit interface, transactional forks and serialized snapshot coverage.
- External extension provenance is checked during replay; unsafe artifact names and duplicate registrations fail clearly.
- An independent external pack exercises discovery, execution, replay and optional capabilities.
- Existing tests, lint and strict type checks pass; two distinct bug sweeps and fixes are recorded.
- README links a complete pack-authoring guide, including optional-component defaults and custom schedulers.

## Status

Accepted: implementation, documentation, two bug sweeps, follow-up review and full verification are complete. Initial audit found domain branches throughout runner.py, a toy-specific default recording path/policy, no scheduler injection contract, and missing external-pack source provenance in replay.

## Verification

- After fixing import-cycle collection failure, existing regression run: 375 passed, 3 failed in 110.97s. Two failures were old test fixtures relying on the removed implicit scripted policy; made their intended policy explicit. The boundary checker falsely classified `quorum.core.experiments` as a domain package; narrowed that exception and added positive/negative guard tests. No behavioral assertion was removed.
- First extension contract run: 22 passed in 11.15s.
- Correctness-sweep regression set: 52 passed in 21.42s (`tests/core/test_extensions.py`, `test_boundaries.py`, `test_recording.py`).
- Integration/adversarial extension set: 33 passed in 11.67s (`tests/core/test_extensions.py`).
- Ruff and strict mypy passed (56 production source files). Full final suite passed; see final verification below.

## Sweep 1 — correctness and requirement coverage

Inspected the original runner and extracted validation/defaults, model setup, actor timing, observer projection, artifacts, paired arms, report generation and sensitivity failure handling. Inspected scheduler candidate/commit ordering, custom state copying and snapshot hashing; confirmed required versus optional interface methods.

Findings/fixes:

- Runner selected concrete scenario/state types and silently treated non-E1 reports as toy reports. Replaced this with `ScenarioPlugin` discovery; moved each domain implementation into its package. Unsupported capabilities now fail explicitly.
- Core actor config assumed `scripted` and the default output path was `runs/toy`. Policy is required and output defaults to `runs/run`; existing YAML profiles already specify policies. Updated two test fixtures that relied on the former default.
- Introducing the artifact interface caused an import cycle through experiment recording. Moved annotation-only dependencies behind `TYPE_CHECKING`; import/collection and fresh-process tests pass.
- Original scheduler forks returned a base `Scheduler`, losing subclass behavior. Added `SchedulerProtocol` injection and subclass-preserving independent forks. Reject forks that return the committed queue. Tests cover custom history, snapshots, successful execution and failed-transition rollback.
- Arbitrary artifact filenames could escape a directory or replace framework projections. Validate all names/content before any artifact writes. Initial traversal/reserved-name regressions pass.

Verification: 52 targeted cases passed after fixes; strict typing passed. Existing sensitivity failure regression is included in the final full suite, preserving the supplied execution callback and per-variant failure accounting.

## Sweep 2 — integration and adversarial behavior

Inspected discovery collision/malformed-provider handling, direct engine registration, external source identity, record/replay composition, installed-package behavior, case-insensitive filesystems and unsupported capabilities. Reviewed the framework AST import boundaries and source defaults; no pack/example imports remain in core, bootstrap, runner or CLI.

Findings/fixes:

- Framework-only source fingerprints did not cover an independently installed pack. Runner construction attaches provider class, entry-point/distribution identity and source hashes; generic recording persists them and replay compares them. Source changes and removed provenance are rejected in tests. Extra non-Python resources/dependencies require explicit source roots and pinned application dependencies, documented in the authoring guide.
- Broken entry-point imports leaked raw import exceptions. Added an actionable extension-loading error; duplicate names and wrong classes also fail explicitly.
- Case variants could collide with reserved names or each other on Windows; device names/trailing dots were another portability failure. Added portable filename validation and whole-export collision checks. Tests verify rejection before writes.
- Custom snapshot types could fail only after output directory creation. Runner now checks the complete initial snapshot against the codec before recording. An unregistered custom snapshot fails before output creation.

Verification: 33 extension cases passed after these fixes, including fresh-process CLI discovery/run/replay/analysis, two-seed paired experiments and report generation. Source and declaration checks pass. A third focused review inspected the final filename validation, snapshot preflight, unchanged default scheduler ordering, and provenance comparison; the follow-up external typing check found one packaging issue, fixed below.

## Follow-up review — external type consumption

Strictly type-checking the separate example exposed a missing `py.typed` marker in the framework distribution. Runtime tests alone did not catch this: external type checkers treated public interfaces as untyped. Added the marker, rebuilt the wheel and verified it is packaged. The example then passed strict mypy (one source file), without ignored imports or weakened checks. No executable Python, replay-hashed file or runtime semantics changed during the full-suite run. The example also publishes its own marker.

## Decisions and compatibility

- Use an abstract `ScenarioPlugin` for required construction and optional capability defaults; existing narrow runtime contracts remain `Protocol` interfaces. `SchedulerProtocol`, `ArtifactExporter` and `RunExecutor` make the new boundaries explicit.
- Built-ins use the same installed entry-point path as external packs. Only packaging metadata names built-in scenarios; no Python discovery table or fallback imports exist.
- Keep `sensitivity` as a generic named-analysis compatibility alias. Market mechanics live entirely in the market plugin.
- Artifact registration is explicit so engines composed directly through public APIs also use their registered exporter. No engine state-type inspection remains in the runner.
- A bare embedded engine still has no durable recorder. Direct external composition must supply matching implementation provenance itself; standard runner APIs attach it automatically.
- New source fingerprints intentionally require new recordings. Do not weaken exact replay to load pre-refactor runs.
- Live-provider acceptance and snapshot resume remain outside this change; no live call was made.

## Final verification

Installed-wheel evidence: built both distributions offline and installed them in `runs/extensions-wheel-env`. Verified both imports resolve to that environment's `site-packages`, not the source checkout. Twelve CLI operations passed: external validate/run/replay, two-seed/two-arm experiment, report, named analysis, four arm replays, and built-in toy run/replay. Counter result was 6; experiment arm results were 3 and 6 for both seeds. Logs: `runs/extensions-wheel-proof/commands.json` and `imports.txt`. A separate installed-wheel execution verified that no `quorum.packs` or `quorum.experiments` modules were imported (`domain-imports.txt`). Both wheels include their typing markers, and downstream strict typed imports pass with an independent mypy configuration.

Ten changed documentation/example files passed local-link checks; generated run schema matches `RunConfig.model_json_schema()`. Full final regression/E2E result: **455 passed in 2019.91 seconds (33m39s)**, with no skips or failures. See `runs/extensions-final-tests.log`, `runs/extensions-final-e2e` and `runs/extensions-wheel-proof` for retained local evidence.

Scripted E1 behavior preservation: the freshly verified `scripted/verified-results.json` is exactly equal to the scripted profile in the previously accepted `docs/reports/e1-e2e-results.json`, including every run metric and paired result. All ten scripted runs and fresh-process replays passed before this comparison.

Both E1 profiles now exactly match the previously accepted per-run metrics and paired results, including the fake profile. All 15 full runs and all 15 fresh-process, network-blocked replays passed, and both reports were generated. All E1 run manifests match current source fingerprint `1322fc46b2564490a1cfb2492f5be3d942720d679fe8218db02946aa1d67f7fb`.


Final command: `uv run --locked pytest -q tests/core tests/toy tests/market tests/e1 tests/e2e --e2e-output runs/extensions-final-e2e` — 455 passed. The explicit test paths load the E2E-specific output option during argument parsing. Initial invocation without explicit E2E paths was rejected before collection; no acceptance result is attributed to it.

`uv run --locked ruff check .`, `uv run --locked mypy src` (56 source files), strict example typing, downstream typed imports against installed wheels, documentation links/schema, and `git diff --check` passed. Thirty-three new extension cases plus one boundary-check regression bring the prior 421 cases to 455. All applicable acceptance criteria above have evidence; no unresolved defect or undocumented deferral remains in this refactor. The previously outstanding live-provider/M11 acceptance is unchanged.
