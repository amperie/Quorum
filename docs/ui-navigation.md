# Experiment, arm, and run navigation

The top bar offers **Experiments** and **All runs**. The former lists recorded
studies and their descriptions; the latter reloads current runs and clears the
experiment, arm, and search filters. No persistent sidebar lists deleted runs.

An experiment opens arm cards and a matrix of episodes/seeds against arms. Each
cell contains the current runs, statuses, and descriptions. Multiple attempts are
shown separately; an empty cell does not imply a zero result. Selecting an arm
filters the run table. Its columns identify the run, arm, and experiment separately.
Run details include breadcrumbs, study/arm/run descriptions, and a run selector.

The baseline and comparison arm selectors let the user choose a pair explicitly.
A matrix comparison is enabled only when the same episode and continuation seed
have exactly one run in each selected arm. It does not assert configuration
equivalence or causal validity; existing comparison checks remain in force.

Names and descriptions are plain text from recorded configuration. See
[configuration fields and examples](config-reference.md#names-and-descriptions-in-the-explorer).
Experiment and run names do not replace stable IDs. Repeated single runs receive
distinct experiment versions, allowing the same readable name on multiple attempts.
No database migration is needed. Legacy records retain pack descriptions where
available and explicitly identify missing run descriptions.

The navigation API reads bounded metadata, not model calls or evidence artifacts.
It checks the storage revision and returns a conflict if the hierarchy changes
during the read. It pages the storage query and limits the matrix to 1,000 current
runs. Larger experiments remain inspectable through All runs; individual run
details show a size-limit explanation instead of an incomplete run selector.
Deleting runs refreshes the matrix; retained experiments show an explicit empty
state when no runs remain.

## Phases and bug sweeps

1. **Metadata and API.** Sweep one found that arbitrary top-level metadata is not
   registered by the storage contract; descriptions were moved into the typed,
   recorded configuration. Sweep two covered legacy records, empty arms, duplicate
   seeds in different episodes, paging, authenticated API access, and deletion.
2. **Navigation UI.** Sweep one caught missing registration of the new JavaScript
   asset. Sweep two covered reloads, run switching, matched comparisons, missing
   and duplicate cells, literal rendering of HTML-like descriptions, and narrow
   screens. Visual review prompted separate Run, Arm, and Experiment columns.
3. **Integration.** Sweep one caught collisions between repeated single-run
   experiments after introducing readable names; distinct version identities fixed
   the collision. Sweep two covers complete browser flows, empty-state refresh
   after deletion, bounded navigation fallback, configuration, APIs, and replay.
   The advanced arm filter and arm breadcrumb are synchronized, including clearing
   the filter to return to all arms in the current experiment.

Focused regressions: `tests/test_navigation.py`,
`tests/test_ui_navigation_display.py`, and hierarchy cases in
`tests/test_explorer_browser.py`. The browser suite uses real HTTP servers and
disposable backend records. Service-backed acceptance uses
`tests/run_services.py` with isolated PostgreSQL and MinIO instances.

## Acceptance — November 29, 2026

- Configuration, navigation API, core experiment, and overview sweep: 61 passed.
- Lifecycle, replay, mocked-provider E1, HTTP, and overview sweep: 41 passed.
  These two scopes overlap; counts are not additive.
- Full file-backed browser/display sweep: 28 passed.
- Final isolated-service gate: 11 passed, covering hierarchy and deletion on both
  file and PostgreSQL/MinIO backends, plus metadata API and size-limit handling.
- After synchronizing the advanced arm filter, the complete hierarchy → run →
  comparison → deletion → reload flow was rerun on both backends: 2 passed.
- Each service gate passed 13 migration checks and stopped its disposable
  containers. Ruff and scoped mypy checks passed.

The live-provider tests in these scopes use mocked responses. No paid model calls
or changes to existing user runs were made. Restart an already-running UI server
to load the new navigation API and asset route, then reload the browser.
