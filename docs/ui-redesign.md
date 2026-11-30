# React workspace redesign

Branch: `ui/react-workspace-redesign`. Baseline: `d7b7e7c`.

## Stages and acceptance

1. Stabilize: stale request errors cannot invalidate a newer selection; chart
   tests distinguish optional featured charts. Check request correctness and
   duplicate visual content separately.
2. Design: task walkthroughs, hierarchy, screen sketches and parity inventory.
3. Foundation: React + TypeScript + Vite, Python-served static build, explicit
   navigation and scoped asynchronous lifecycles.
4. Discovery: experiments, conditions and a single canonical run browser.
5. Analysis: individual run workspace with shared filters and focused panels.
6. Comparison/actions: multi-run evidence, lineage, branching and deletion.
7. Acceptance: functionality audit, usability review, bounded browser E2E,
   build/install documentation, commit and push.

Each implementation stage has correctness and usability review passes plus
focused validation. Preserve exact microseconds, pinned reads, missing data,
scenario metadata, lazy requests, downloads, keyboard interaction and mobile use.
Keep outcomes descriptive; do not infer scientific validity.

React with TypeScript and Vite fits this client-side workspace: React owns
navigation, tabs, selection and request lifecycles; FastAPI keeps the existing
API and serves the compiled assets. Server rendering adds no useful capability
to this authenticated evidence explorer. Existing SVG and evidence renderers
remain isolated ES modules, preserving precision and interactions without an
unnecessary chart-library rewrite. Their dynamic pack-data boundary remains
gradually typed; the migration does not claim full TypeScript coverage.

## Layout decisions

Experiments contain conditions (arms) and repetitions. Runs are executions at
their intersection. Parent/child branches are execution ancestry, not conditions.
Use breadcrumbs for location and explicit selectors for alternate grouping.

```
Quorum                                  Experiments | All runs
Experiments / Study / Condition / Run
Page title                                      relevant actions
Description / identity
Tabs: one active content workspace
```

Experiment: Results | Runs | Conditions. Results contains aggregate charts and
episode-level explanation, with progressive disclosure for timeline and source
details. Runs has one table, filters, selection and comparison. Conditions
explains arms and offers the repetition-by-arm matrix as an alternate view,
never stacked with the run table. Selecting a run replaces the workspace.

Run: Overview | Timeline & decisions | Charts | Outcomes | Technical evidence.
Keep shared time range/category/participant filters above panels; explicitly
state that recorded metrics and technical files are not recomputed by filters.
Overview contains participant summary and profiles, timeline contains activity,
charts contain exact selectable measurements, outcomes are pack-defined, and
technical evidence contains configuration, metrics, artifacts and ancestry.

Comparison: clearly named baseline and selected runs, outcome differences,
aligned timelines/inspection and optional raw audit. Branch creation is an
explicit action on the run, with review before launching.

Use document scrolling, compact headers and horizontal overflow only for wide
data tables. No fixed-height nested vertical workspaces. Restore the previous
list scope on return and preserve URL state on reload/back/forward.

## Keep / move / remove

Keep filtering bubbles, histogram zoom, previous/full-range controls, charts,
tooltips, exact evidence links, participant profiles, selection and bulk actions.
Move run details and comparisons to dedicated screens. Move arm definitions and
the repetition matrix to Conditions. Move raw inspection into expandable details.
Remove stacked duplicate run browsers, duplicate generic featured charts, global
feature monkey patches and unrelated actions from analysis headers.

## Parity checklist

- Authentication, reload, disconnect and scoped refresh.
- Experiment discovery, arm/repetition navigation, search, sorting and pagination.
- Individual and bulk run/experiment deletion, blockers and cleanup progress.
- Run overview, cohorts/agents/subjects/spaces, category bubbles and time zoom.
- Activity pagination, decisions, observations, model calls and source events.
- Exact charts, missing values, expected bands, overlays and keyboard tooltips.
- Experiment outcomes, paired explanations, recorded timelines and downloads.
- Baseline swapping, multi-run comparison, divergence and inherited history.
- Branch review/launch/cancel/status, evidence and comparison.
- Mobile layout, keyboard navigation, stale/error recovery and no hidden reads.

## Validation record

Record completed stage checks here; historical counts elsewhere are not current
acceptance results.

- Stage 1: request-lifecycle and chart duplication sweeps complete; 16 focused
  browser checks passed. An old run's delayed 409 no longer hides a newer view.
- Stage 2: task/layout walkthrough completed against current source and tests.
  The sketches above define a single active workspace, explicit condition versus
  ancestry semantics, and the feature inventory used for migration validation.
- Stage 3: React/TypeScript production build and three route tests passed.
  Scoped async resource hooks cancel superseded reads; exact SVG/evidence
  renderers are ES modules with explicit context instead of ordered global
  scripts. Compiled assets are served by FastAPI.
- Stage 4: dedicated workspace navigation, grouping and condition matrix are
  implemented; three hierarchy/tab/comparison browser workflows passed. Review
  removed stacked run tables and separated aggregate results from one repetition.
- Stage 5: React owns run tabs and shared selection lifecycle. Fourteen renderer
  tests passed, including exact charts, tooltips, paging and stale requests. Three
  run-usability workflows passed after fixing selection changes during mounting.
  Visual review moved tabs above filters, collapsed participant controls and
  reduced the filter strip on Technical evidence.
- Stage 6: both file-backed branching workflows passed (including replay and
  multi-run chart visibility); experiment deletion/blocker/cleanup checks passed.
- Stage 7: final functionality audit covered every checklist area above. The
  broad parity pass passed 28 checks; three failures exposed an inaccessible
  switcher label and outdated layout expectations, subsequently repaired and
  retested. Loading selection controls are now disabled until data is ready.
  The final 14-workflow acceptance run passed on file and PostgreSQL/MinIO
  storage (four minutes), with 13 database setup/migration checks also passing.
  A later focused pass passed ten checks for the final layout, keyboard skip
  link, history/filter restoration, shared scope, profiles and request races.
  Its one remote-storage duplicate was skipped because that pass used local
  fixtures; the earlier both-backend acceptance run had no skips.
  Nineteen renderer/build/asset checks passed, plus TypeScript, ESLint, three
  route unit tests, scoped Python lint/typechecks, and the production build.
  `quorum ui install` was exercised with the lockfile. The wheel was inspected
  and its compiled assets matched the source build byte for byte.

## Final usability and parity review

- One active experiment, run or comparison workspace; no duplicate stacked
  run browsers. Conditions and repetition pairing remain available separately.
- Results starts with outcome summaries, followed by bounded-height charts;
  individual repetition explanations load only when requested.
- Run tabs precede shared filters. Participant controls and raw evidence use
  progressive disclosure. Technical evidence hides unrelated filter controls.
- Filters, grouping, scope, tabs and browser history survive navigation; errors
  and stale reads cannot silently replace newer evidence. Refresh recovers a
  stale pinned view.
- Primary tables, event lists, metrics and artifacts use document scrolling;
  wide tables scroll horizontally. Raw JSON/code and modal dialogs remain
  bounded. Desktop and 390px mobile screenshots were reviewed.
- Charts retain exact values, missing-data handling, overlays, expected bands,
  tooltips and evidence links. Existing scenario renderers and all backend
  read/write contracts remain in use. Branching and deletion retain review,
  dependency checks and progress reporting.

Validation uses real disposable stores and scripted/fake models. It does not
claim live-provider coverage or a new human usability study. The existing
1,000-run hierarchy and 20-run comparison limits remain; hierarchy failures
provide a route back to the filtered run browser.
