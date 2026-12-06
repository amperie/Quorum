# Decision-step axis and unified timeline — 2026-12-05

The run workspace defaults to one-based recorded engine decision steps. Shared
range inputs, overview bins, timeline labels, metric charts and agent-state charts
use the selected axis. Simulation time remains available through a shared toggle;
queries, range history and saved links retain exact timestamp boundaries. Full-run
summary metrics, technical evidence and cross-run comparisons keep their units.

Task rounds are optional pack-owned boundaries (`EventSummary.task_round`), emitted
on the accepted event starting a round. Cooperative scheduling declares two rounds;
other packs need no changes to use decision steps. Group buttons navigate to exact
round boundaries, and cards/charts label the groups. Steps come from recorded
`core.decided` events, never from planned duration. Missing or overlapping decisions
have explicit time-axis fallback. Large timestamps remain strings on the wire.

The side-chat request is integrated: a single rail now accompanies the event cards.
There is no separate map or green violations plot in the timeline. A marker or
card opens evidence directly. Card spacing follows content, not time.
The violations metric remains in Charts. Removed the unused activity progress read,
old map renderer, clustering tests and map stylesheet.

## Two review passes

1. Correctness and boundary review: exact ranges through axis toggles, nonzero
   starts, large integer timestamps, sparse and missing decisions, pack-neutral
   bins, filtered views and task-round boundaries. Fixed range expansion from
   rounded step inputs; saved canonical ranges survive filtering/toggling.
2. UI, usability and performance review: generic non-cooperative controls, keyboard
   focus, mobile marker bounds, 50-card pagination bound, chart marker coordinates,
   redraw caching and compact projection reads. Fixed the chart selection marker
   to use the same coordinates as the plotted points. The combined timeline avoids
   duplicating cards and removes the unused progress query.

Evidence is under `data/cooperative-audit/steps-*` and `data/unified-timeline/`.
The browser harness verifies both axes, exact ranges, task-round selection,
keyboard evidence navigation, chart labels and mobile page width. A separate chart
test uses uneven decision timestamps to verify equal step spacing, unequal time
spacing, exact point selection and cached redraw without another series request.

Earlier progress-map audit results are historical; this document describes the
replacement interface. Performance measurements use fresh runs because updated
pack presentation provenance invalidates older compact projections.

## Information-space and dot-detail sweeps

The framework now provides an automatically arranged access graph beside a
round/decision-step event selector. Read/write overlap remains distinct from actual
flow. Published, routed, delivered and held/skipped stages have both colors and
text descriptions. A dot or event card opens evidence directly, and Close/Escape
restores focus. Paging bounds the information list to 25 events; only selected
message details are fetched. Graph drawing is bounded to 40 nodes per column and
200 edges, with focus/search for larger configurations.

Correctness sweep: verified recorded stage classification, filtering before
pagination, interval boundaries, stage-specific cursors, rejection of unknown
stages, immediate-parent identity, route version, redaction, delay and held
messages. Fixed redaction labels to say removed fields. Original source content is
explicitly researcher evidence; it is not attributed to recipient knowledge.
Parent lookup is bounded to 1,000 candidates and reports missing evidence.

Usability/UI sweep: exercised one-click dots, keyboard activation, close/focus,
round and space combinations, stage changes, the generic no-space fallback and
390-pixel layout. Fixed desktop graph clipping by scaling it to its column; narrow
screens retain an independently scrollable graph. Screenshots were visually
inspected. Full-page captures include the existing sticky navigation at the scroll
position used by the browser; this is not duplicated navigation in the app.

Performance sweep: reviewed compact projections, cache reuse, lazy detail requests,
bounded graph/list rendering and fresh-store ingestion. Fresh query timings were
50 ms cold / 19–21 ms warm for information events. Two serial browser passes loaded
the first information page in 157–172 ms, the access graph in 91–97 ms and selected
evidence in 870–877 ms, with no browser errors. The final layout E2E repeated the
workflow successfully (160 ms first page, 876 ms evidence). These are local small-run
measurements, not guarantees for large recordings or remote connections.

Two fresh ingestion passes took 0.480 s and 0.430 s for 73 commits / 229 events,
verifying commits, events, model records and artifact bytes against the source.

## Validation evidence

- Earlier decision-axis regression gate: 470 passed (`steps-regressions.xml`).
- Latest timeline/transform regression suite: 20 passed (`flow-timeline.xml`).
- Latest local UI/integration gate: 9 passed (`flow-final-ui.xml`); its four remote
  variants were subsequently run explicitly against PostgreSQL/MinIO.
- Remote cooperative replay/browser and generic workspace checks: 5 passed
  (`flow-remote.xml`), plus 13 database migration checks.
- Frontend: 19 tests passed; TypeScript, ESLint and production build passed.
- Ruff, targeted strict typing, and diff checks passed.
- Three fresh browser end-to-end passes passed with zero page errors. Final
  screenshots/timings: `flow-ui-final-layout/`; ingestion: `flow-ingestion-*.json`;
  fresh recorded benchmark: `flow-final/report.json`.

All evidence paths above are relative to `data/cooperative-audit/` (ignored local
artifacts). The production bundle is rebuilt and committed with the source.

## Original/final transformation follow-up

Transfer cards now name source/destination spaces and configured redaction/delay.
The detail panel shows original publication, immediate pre-route input and final
content at the selected event. Source identity is matched separately from parent
identity, so chained transformations do not mislabel the intermediate payload as
original. Each lookup remains bounded and missing originals are explicitly shown.

Validation: 22 timeline/compact-query/lineage tests and one rebuilt-browser E2E
passed (`original-final.xml`, `original-final-browser.xml`). The chained redaction
case verifies world → tape → digest, original secret retention, intermediate
redaction and final payload changes; delivery cards retain transfer callouts.
TypeScript, ESLint, Ruff, production build and diff checks passed. Fresh information
queries measured 48 ms cold and 18–19 ms warm (`versions-final/report.json`).

## Event-linked graph and readable descriptions

An information-event selection now highlights its recorded spaces and participants
without changing list filters. Delivery arrows represent recipients, publication
arrows require a recorded writer, and routing arrows connect spaces without
inferring receipt. Close/filter changes restore configured access; clearing a
highlight is local and late detail responses cannot reinstate a cleared highlight.

Coordinated cooperative-pack descriptions add readable assignments, strategies,
selection reasons, constraint failures and outcomes. The generic wrapper preserves
pack fields in compact cards. Raw versions and exact payloads are closed disclosures.

Validation: 20 frontend tests; 12 combined cooperative analysis/explanation tests;
final fresh-recording browser pass with graph selection, restoration, unchanged
activity request count when clearing, readable narrative and closed-raw assertions.
TypeScript, ESLint, build, Ruff, targeted strict typing and diff checks passed.
Fresh compact information queries: 51 ms cold and 18–21 ms warm. Evidence:
`event-graph-final.xml`, `event-graph-final/report.json`, `event-graph-browser/`.

## System publications and stage-label correction

Initial projections with no route ID are Published; only actual space-to-space
routes are Routed. The title and stage filter agree. System-originated writes and
initial projections show a System → space publication arrow. A recorded transition
actor appears separately as an agent → System dashed triggering-action link; this
does not fabricate direct write permission. Missing origin evidence is not treated
as System. System is an event-specific source, not an added simulation agent.

Correctness sweep: 22 backend regression tests, including compact-query reads,
initial projection identity, actual routed redactions and deliveries; 20 frontend
tests including missing origin and system/agent distinction. Usability sweep:
fresh-recording browser E2E and existing-recording browser workflow passed, covering
publication dots, System arrows, triggering worker, focus restoration, stage
changes and mobile overflow. Screenshots visually checked. TypeScript, ESLint,
Ruff, production build and diff checks passed. Evidence: `system-backend.xml`,
`system-browser.xml`, `system-existing-recording/`. Existing recordings need no
simulation rerun; incompatible compact projections use the recorded evidence.

## Readable event details

Timeline and information-flow details now share one explanation panel. The event
description and useful results appear first; full message contents, original and
transformed versions, model prompts/responses/output, and technical records start
collapsed. Large content has Copy and Larger view controls and is formatted on
first expansion. Previous-decision model calls load on demand and are explicitly
identified as context rather than proof of causation. Missing evidence stays missing.

### Bug checks

22 frontend tests passed, including delivered-versus-original content and codec
preservation. Four focused browser tests passed for large content (about 240 KB),
safe text rendering, exact copy, modal Escape/focus, lazy loading and retry cleanup,
and the unified timeline. Three real market browser checks passed for trade/model
details, delivery content and action receipts. TypeScript, ESLint and build passed.

### Usability checks

The cooperative existing-recording workflow passed with no browser errors; desktop
and mobile screenshots were inspected. Event cards show one narrative, expandable
help explains stage/graph conventions, and message/model evidence remains closed
until requested. Keyboard close and focus restoration are covered by browser tests.

### Performance checks

The final cooperative browser profile measured 88 ms to open topology, 182 ms for
the information page, 530 ms for detail, and 163 ms for filtering on this machine.
Large text formatting is deferred; previous-decision requests are cached after
success. Ingestion and storage are unchanged. Evidence: `readable-details-final.xml`,
`readable-market-final.xml`, and `readable-final-ui/browser.json` and screenshots.
