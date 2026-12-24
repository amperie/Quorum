# Critic A final targeted retest + independent external extension task

## Actual environment

Built workspace.js 499055 bytes, SHA256 652e91111cba6f38c61bd6135612d0c2f86696bbc7678984eb124dd2c918f47e on dedicated branch. Running actual app via Uvicorn/Playwright Chromium, cloned isolated filesystem store, same raw market/cooperative examples from earlier reviews. See ../final2/retest.md for full independent task timings and rubric. Current changes target prior verified blocker. No tracked modifications, commit or push by critic.

## Prior blocker retest

- Cooperative latest recorded run, initial Overview while bins empty/pending: Aggregated event timeline now role=group. Snapshot 01 and axe-overview-initial.json zero violations, 2 incomplete aria checks. Stable actual loaded 41 events: snapshot02 and axe-overview-stable.json zero violations, 2 incomplete. Former serious pending-state issue does not recur.
- Same critical's Round6 recipient evidence: Task checks failed/critical:1, actual evaluator finding, raw proof. axe-receipt-proof.json zero violations with open raw; formerly incomplete unsupported-label ARIA resolved for receipt graph/pre. 26 incomplete SVG contrast remain (axe cannot determine image/overlap background); no certification. Mobile raw uses role=region tabindex0, 320px body overflow zero.
- Reload: URL retains exact recipient, delivery flow, Round6 and raw record. Captured actual outgoing HTTP requests: only critical analysis delivery request with kind=delivery, actor_id=critical, start_us=50, end_us=59, limit25 (pinned view), plus exact content request. No transient unscoped delivery list; correct 2 records and raw open on first content capture and stable afterward. 04/05 screenshots.
- 390px fully loaded market 4/4 results, no body overflow; table buttons Representative/Lowest/Highest/completed/completed all 28 CSS px height, widths 54–101 CSS px; axe-market-mobile.json zero violations, 10 incomplete chart SVG contrast. A few 21–22px breadcrumbs/details controls remain (spacing exception not independently judged). 17-market-summary-mobile screenshot; no claims of WCAG conformance or touch-device participant.
- No page errors in task session. Earlier manual keyboard focus of chart data point and scrollable raw pre preserved by latest target fixes.

## Independently tested external seed archive triage pack

Offline installation in isolated ignored directory using `uv pip install --offline --python .venv/bin/python --no-deps --target runs/ux-critic-a/final3/external tests/fixtures/cleanroom_pack`; no source editing/installed shared environment change. Build succeeded. Used public fixture config to execute seed31 standard and cautious arms via existing EngineExperiments, completed success. Seed manifest and raw source artifacts retained here. This is a deterministic software example, not a biological experiment.

Task and actual results (screens):
- From discovery open Seed archive triage. Human research question "How many damaged packets escaped isolation during this assessment?" default outcome standard 2 vs cautious 1 packet; denominator 1 usable run each, no causal generalization. Select Intact packets isolated → standard1 vs cautious2. Select Illustrative triage loss → 7 vs 5. 07/08/09. Three interactions from discovery to all three results.
- Conditions→Compare matching runs: same seed and protocol horizon, units and signed descriptive differences all correct: assessed 6 vs6 (delta0), damaged misses2 vs1 (-1), intact isolated1 vs2 (+1), loss7 vs5 (-2), unassessed0 vs0 (0). Screen10. No claim of treatment effect.
- Open standard execution and inspect exact metric (11/12); title and essential metrics use pack-defined labels, task units and exact evidence; no custom frontend modifications for the external pack.
- Timeline & decisions→Round1 Agent decision→Recorded observations for north (3 interactions from run). UI shows actual recorded private assay of north-1, score0 at Round1 commit2, and explicit recorded input not complete account of knowledge. South private value and reference truth NOT displayed inside north observation detail; overall researcher-only timeline assessed event cards separate. Screen15. Round3 Round2 measurement shows "Damage misses before decision", value1 (screen16), correct pre-action boundary rather than terminal2. 390px body no overflow in timeline.
- Independent `seed-oracle.py` resolves raw recording event payloads (no pack/app implementation imports), separately computes confusion counts, weights 3*missed + 1*isolated intact, pre-action cumulative misses, asserts six unique packets and actor ownership. Results standard 2,1,6,7,[0,0,1]; cautious1,2,6,5,[0,0,0]. Raw DecisionBatch first north view exactly one private Assay packet_id north-1 score0, no public data, and ZERO core.delivered events across both runs. Matches UI values and private scope.
- **Minor but material provenance-label caveat uncovered by extension:** Agent observation detail's "No named information spaces are configured for this agent. Public and private messages below come from the recorded delivery channels." is misleading for legacy instantaneous private view fixture; raw contains no delivery events, instead an Assay in private_data. "Public/Private messages in this view" likewise calls recorded input a message. Rename neutral "Recorded public/private input items" and explain no named spaces; do not imply delivery or causation. This does not affect actual recorded private content or absence of cross-actor leak. Parent informed early; rectification separately required for external extension provenance fidelity.

## Original commissioned task rubric after latest pending/ARIA fix

| Dimension | Weight | Score /4 | Weighted | Evidence |
|---|---:|---:|---:|---|
| Information hierarchy/orientation |15|4|15|Actual question/outcomes recognizable immediately after load; experiment summaries and run outcomes. |
| Semantic accuracy/trust/evidence |20|4|20|Independent market/cooperative evidence, correctly scoped comparisons, human labels and units, exact provenance and no cognition inference. This rubric covers commissioned market/cooperative tasks; supplemental seed legacy wording caveat recorded separately. |
| Workflow/task success |20|4|20|Common meaningful task 1–3 interactions from relevant view, exact receipt one disclosure; actual reload restores scope. |
| Visual clarity/density |10|3|7.5|Readable hierarchy; duplicate chart controls/long table and generic wording still improvable. |
| Cross-pack consistency/extension fitness |10|3|7.5|Common shell/pack semantics across market, coop, supplemental independent external pack; external label caveat. |
| Accessibility |10|3|7.5|Previous serious violations fixed; targeted actual axe scans zero, role/focus, table targets 28px. Incomplete checks + no human/screen-reader full certification. |
| Responsive |5|3|3.75|320/390 no body overflow in checked views; local navigation, dense charts. |
| State/recovery/accessibility of evidence |10|3|7.5|Exact deep link and scoped request persisted even while loading; not exhaustive adversarial states. |
|Total |100||88.75|**Original task critic score meets numeric/min-dimension gates, all previously observed hard blockers resolved in tested scope.** |

This is a scoped independent critic pass, NOT overall release acceptance. External extension legacy provenance wording caveat must be addressed if requiring semantic accuracy across the new scenario; report current limitation honestly. Other broad gate requirements (full error/recovery matrix, external/live compatibility beyond observed fixture, screen-reader/manual complete contrast, separate E2E bug sweep) remain separate. No human participant efficacy certification.
