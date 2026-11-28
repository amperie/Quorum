# Two additional bug sweeps

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Baseline: local commit `63c1bb8`. These are two distinct passes by the same reviewer, following the earlier three sweeps.

## Sweep 1 — timing and lifecycle interactions

Revisited recall sizing, multiple stock loans, partial/full voluntary covers, delayed settlement, reserve release, risk restrictions, scheduling order and delivery visibility. Followed the interaction through risk, broker, margin, matching and clearing; reviewed the fix against accounting invariants and exact replay.

**Finding:** a recall buy-in used the outstanding loan quantity even when a cover trade had already executed and its shares were awaiting settlement. The reproduced five-share short bought ten shares instead of five. This unnecessarily spent cash and created an unintended long position.

**Fix:** cap the buy-in by both the recalled loan and aggregate borrowing still uncovered by pending share receipts. Settled available inventory is released through the existing reserve/loan-return path before sizing. Pending receipts remain obligations until normal settlement; the fix does not fabricate early repayment.

**Regression evidence:** single-loan cases cover zero, three and five voluntarily covered shares. Two simultaneous recalls cover zero, three, five and ten shares voluntarily; all four cases record and exactly replay the full run with network access disabled. Assertions check total cover quantity, final flat economic position, repaid loans and engine accounting invariants. The focused margin suite passed 35 tests.

## Sweep 2 — malformed inputs and failure recovery

Revisited codec/registration rejection, authenticated proposals, model output parsing and budget accounting, observer fallback, serial and process experiment status handling, report path/identity checks, durable journals, failed-run replay and artifact projections. Existing regression coverage is rerun across the whole repository.

**Finding:** replay accepted a finalized manifest whose top-level status contradicted the actual recorded and replayed result. Both completed-to-failed and failed-to-completed mutations reproduced acceptance before the fix. Thus a successful replay did not establish that the manifest's completion label was accurate.

**Fix:** require manifest status to equal the replayed result status, in addition to the existing complete result/projection and journal checks.

**Regression evidence:** both real completion states first replay unchanged successfully; flipping only the manifest status must then raise IntegrityError. Both new cases failed before the consistency check.

## Follow-up review and verification

The recall change preserves pending obligations and checks aggregate coverage across loans. The replay change preserves legitimate failed-run replay and rejects contradictory finalized labels. Neither change relaxes an existing acceptance check. Nine regression cases were added. No finding from these two passes remains unresolved.

- `uv run --locked pytest -q tests/core/test_recording.py tests/market/test_margin.py`: **56 passed in 20.24s** after both fixes, including the four network-disabled multi-loan exact replays.
- `uv run --locked pytest -q`: **378 passed in 100.90s** on the final source. The earlier recall-only full run passed 376 tests before the two status regressions were added.
- `uv run --locked ruff check .`: passed.
- `uv run --locked mypy src`: passed, all 52 source files.
- `git diff --check`: passed.
- No skipped tests, weakened assertions or stubs were introduced.

Historical full-market, installed-wheel and 50-arm fake-pilot artifacts remain evidence for their recorded source revisions; they are not relabeled as results for this patch. These sweeps make no live-provider calls. The previously pending live-provider acceptance gate remains pending. Review and regression testing reduce known defects but do not establish that no further defects exist.
