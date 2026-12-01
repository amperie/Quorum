# Information-space enforcement code review

Date: 2026-11-30. Checkout: canonical Quorum repository, `main`. Existing
uncommitted market work and documentation changes were preserved. No paid model
calls were made for this review.

## Scope and fixes

Reviewed core space publication, routing, delivery, actor views, observer inputs,
feedback, market feed provenance, model prompts, E1 composition, and checkpoint/
branch reconstruction. Storage and researcher inspection retain their documented
separation from simulated actor access.

| Gap | Fix and regression evidence |
|---|---|
| Command receipts used direct private delivery even with delayed market space feeds | Added optional `ActorBinding.feedback_space_id`; market bindings select their private source. Trusted scheduled `core.receipt` publications now follow routes, delays, redactions and holds. Tests cover delayed rejected receipts, another actor's exclusion, a receipt-only leak route, and checkpoint restoration with a pending receipt. |
| Raw decision/override/metric projections could expose private observations through ordinary observer access | Require privileged projections for `core.decided`, `core.decision_override`, and `core.round_metrics` when spaces are enabled, alongside existing source/write/projection audit restrictions. Regression checks cover all six kinds. |
| Legacy publication or a scenario view could impersonate a delivered space item | Reserve the space sender and `SpaceItem` payload for engine delivery, as well as the existing message namespace. Reject direct `SpaceItem` values from `view_for()`. Regressions verify failure without publishing partial state. Ordinary legacy data remains supported. |
| E1 accepted market space-feed configuration despite incompatible fixed-role feed consumption | Reject that unsupported combination before execution. Its existing direct-feed experiment remains supported; enabling an auxiliary space does not silently migrate E1 communication. |
| Negotiation prompts discarded delivered branch-information messages | Prompt v2 includes at most six delivered `InjectedInformation` items separately from authoritative facts. Tests cover owner-only exposure, delayed arrival, holds, and redaction. Existing prompt-size rejection remains active. |

The market's private-feed validator now includes `core.receipt` in its route
disclosure checks. Explicit kind filters must opt into that kind to receive
feedback. Feedback source publication occurs at the configured feedback time,
then configured route delays apply; there is no parallel direct receipt.

## Bug sweep 1 — access, disclosure, and delivery

Reviewed reader/writer authentication, trusted system versus actor publication,
private-source routing, raw observer evidence, delayed/held information, wrapper
impersonation, callback isolation, atomic failures, and retained legacy channels.
Regressions and existing access/engine/observer tests passed: **109 tests**, with
two unrelated long E1 cases deselected (20.13 seconds).

The first attempt encountered pytest temporary-directory permission errors and
an existing overbroad architecture assertion that rejected `quorum.core.experiments`
as if it were the E1 wrapper. The rerun used a fresh workspace-local temporary
directory; the assertion now specifically forbids `quorum.experiments` imports.
No production import boundary was relaxed.

## Bug sweep 2 — behavior integration, persistence, and replay

Reviewed the complete negotiation prompt path, fact/message separation, delayed
receipt checkpoint state, recorded views, offline model replay, branch audience
selection, and file-backend ingestion. Added model-prompt and pending-receipt
restore regressions. The validation suite includes the ten-agent/four-round
offline negotiation smoke and its exact replay, plus existing branch and checkpoint
tests. Results are recorded below after completion.

Result: **45 tests passed** across the initial run and one targeted environment
rerun. The initial run passed 44 tests, skipped eight unconfigured PostgreSQL/MinIO
cases, deselected one remote-storage case, and failed one bundle export on Windows
hard-link permissions (253.53 seconds). That exact offline branch export/import
and replay test passed outside the sandbox in 7.03 seconds. Production export
semantics were not changed to accommodate the sandbox.

The ten-agent smoke executed 40 successful fake-model decisions, produced trades,
and replayed exactly. New cases verify pending receipt restoration and owner-only
prompt exposure under normal, held, and redacted delivery. Strict mypy passed all
134 source files; focused Ruff, documentation links, `git diff --check`, and offline
preflight of the 10-run/100-round configuration passed. The two sweep suites overlap
on the market-space regression file; their counts are not distinct-test totals.

## Limits

Space controls enforce configured simulation paths; installed Python packs are
trusted code, not an OS/network sandbox. Legacy observations still need explicit
pack-owned projections and are not silently removed by declaring a topology.
Generic observer callbacks are trusted projection code; privileged access must
be deliberately configured. E1 market-feed migration is rejected, not newly
implemented. This review does not implement strategic memory, dynamic membership,
or a secure agent-facing API.

No live-provider smoke, remote storage suite, full 100-round experiment, or new
Ray cluster execution was performed. Prompt v2 and changed receipt commits mean
the earlier live smoke is historical evidence, not validation of this revision;
existing source-fingerprint replay compatibility checks remain intact.
