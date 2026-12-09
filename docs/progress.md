# Quorum implementation progress

## December 8: agent runtime and information-space metadata

Implemented and committed as `f659a44`: custom/generic agent runtime, explicit
completion and tool loops, shared model profiles/system prompts, market migration,
space descriptions/advertised claims, UI evidence, and author documentation.
The follow-up fixed the task-panel mypy error; all 188 source files passed. Two
additional end-to-end sweeps passed 91 runtime/service and 14 UI/presentation tests;
33 frontend tests and the build passed. See [the detailed audit](agent-runtime-progress.md).
These results are scoped offline/local validation, not live-provider acceptance.
Earlier dated entries follow unchanged.

Current (2026-11-28): pack-owned UI interpretation, bounded evidence reads,
information spaces, raw recording/ingestion and Linux deployment are implemented.
Latest UI validation: 149 broad cases passed; two old browser selectors were
corrected, followed by 28 clean browser cases on both backends and 13 migration
checks. Nova/GPT-OSS access probes succeeded, and a Nova study completed one arm
before source edits stopped it. Full live-provider acceptance remains open.
Use [documentation index](README.md), [UI gates](ui-design-review.md), and
[live timing](e1-live-performance.md). Entries below are chronological evidence,
not a substitute for current source or a single combined test count.
Order: F0–F8, then M0–M11. Market implementation cannot begin before F8.

## Source reconciliation
Read the complete implementation plan and three linked specification documents. Snapshots are in sources/. Source design is v0.7.2 (name revision), newer than the plan's v0.7.1 reference. Conflicts are resolved in decisions.md. No prior implementation or local AGENTS.md was present.

## F0 acceptance checklist
- [x] Editable install and import
- [x] Offline CLI help and valid configuration
- [x] Strict types, unknown fields/schemas, duplicate actors, timing/budget bounds
- [x] Existing output refusal and malformed YAML
- [x] Core import boundary, including checker negative control
- [x] Sweep 1: correctness review and fixes
- [x] Sweep 2: integration/adversarial review and fixes
- [x] Tests, lint and type checks pass

## Remaining milestones
M10 live acceptance and M11 final completion are pending. F0-F8 and M0-M9 are accepted with evidence below. Historical pending entries are followed by their acceptance records.

## F0 evidence — passed
- Editable installation: uv sync --python 3.12 succeeded; Python 3.12.10; dependencies pinned in uv.lock.
- Correctness sweep: inspected every F0 source file, defaults/type constraints, cross-field timing, CLI exit paths, unknown fields and duplicate actors. Removed unused test import. Added nested strict-budget tests.
- Integration/adversarial sweep: inspected YAML loader, filesystem refusal, CLI failures and import isolation. Found Path.exists() missed dangling links; changed to lexists with regression. Added duplicate-key/unsafe-YAML, missing-file, negative-seed and no-network checks.
- Follow-up review: path check change does not create/write output; validation remains read-only. No remaining required F0 defects identified.
- Final commands: uv run --locked pytest -q: 29 passed; ruff check .: passed; mypy: 5 source files passed; python -m quorum --help and validate --config configs/toy.yaml: succeeded.
- Deliberate stage limitation: run/replay report unsupported-stage until F3–F8, explicitly allowed for F0 by the plan. No engine functionality claimed.

## F1 evidence — passed
Acceptance: immutable typed records; scenario/agent interfaces; explicit schema registry; strict canonical round trips; unknown-schema rejection and stable hashes.
- Correctness sweep: reviewed contracts, codec and registry; exercised all concrete records and a toy state. Fixed static typing for dataclass metadata and import formatting. Checked canonical mapping/set order versus significant sequence order.
- Integration/adversarial sweep: tested unknown serialized names, duplicate JSON keys, wrong payload registrations, missing/extra/wrong-typed fields. Found boolean schema version accepted as integer and shallow-frozen mutable payload risk; reject both. Reject undeclared record subclasses and nonfinite record values.
- Follow-up review: schema decoder never imports encoded names; every version now requires exact int type; immutable checks traverse nested records/tuples; payload registry requires exact registered type. No remaining required F1 defect identified.
- Verification: pytest 41 passed; ruff passed; mypy passed across 8 source files. No live provider calls.
- DecisionContext will gain the scoped RNG and model-gateway interfaces in F5; no live or stateful policy execution exists at F1.

## F2 acceptance checklist — pending
Deterministic time/phase/sequence ordering; monotonically assigned IDs; reject past/earlier-phase scheduling; same-phase consequences allowed; half-open horizon; empty queue; max-event cycle protection; snapshot includes pending queue and counters; two sweeps and full regression checks.

## F2 evidence — passed
- Correctness sweep: inspected heap ordering, monotone sequence assignment, clock advance, half-open horizon, past/phase rejection and event-budget boundary. Rejection occurs before counters/heap mutate. No implementation defect found.
- Integration/adversarial sweep: inspected queue-copy aliasing against F1 immutable records, future events at the budget boundary and same-time cycles. Added 20 seeded 100-event permutations checked against an independent sort oracle and frozen-payload aliasing test. No implementation defect found.
- Verification: pytest 50 passed; ruff passed; mypy passed across 9 source files. Future events remain queued at the horizon, and budget exhaustion leaves the pending queue unchanged.

## F3 acceptance checklist — pending
Generic registered scenario execution; current-state validation; atomic state/event/queue commit; rejection and duplicate-action outcomes; rollback on exception/invariant/bad consequence; deterministic IDs/hash; normal horizon and failure status; two sweeps plus regressions.

## F3 evidence — passed
- Correctness sweep: inspected initialization, validation copies, candidate state/queue/events, event identity and commit boundary. Tested exception, invalid invariant, past consequence and unknown event rollback. Metrics had no runtime output check; added registered-record validation so invalid metrics fail the run.
- Integration/adversarial sweep: tested sink write failure, later failure preserving prior commit, duplicate client actions scoped to actor, duplicate command IDs and deliberately mutating validators. Found direct step() failure allowed retry; it now finalizes the run as failed before propagating the error.
- Follow-up review: failed direct-step and run paths retain the last committed snapshot; no success event or pending consequence survives a failed transaction. Canonical hash includes state, queue, counters and deduplication sets. Sink durability is implemented in F6; this milestone establishes the commit-before-publish interface.
- Verification: pytest 63 passed; ruff passed; mypy passed across 11 source files. No required F3 defect remains identified.

## F4 acceptance checklist — pending
Freeze all due-agent views before any decisions; deterministic actor ties; proposal identity/budgets/schema and arrival revalidation; typed delayed delivery, public/private projections and immutable views; engine integration and rollback; two bug sweeps and accumulated checks.

## F4 evidence — passed
- Correctness sweep: reviewed actor authentication, proposal schema/count/byte limits, arrival-time revalidation, frozen views and recurring decision scheduling. Policies receive independent immutable views; valid declared prefixes survive excess-action rejection. Core actions cannot be proposed by actors.
- Integration/adversarial sweep: tested spoofed identities, reserved actions, exceptions, malformed batches, oversized payloads, duplicate/wrong-time views, delayed private/public delivery, and publication rollback. Found actor binding order affected recorded view order and late delivery lacked its actual timestamp; canonicalized actor order and recorded delivered_at.
- Follow-up review: reversed actor registration now gives identical commits, not merely matching final state; historical views exclude messages before actual delivery. Invalid publication rolls back both domain state and delivery changes. Stateless policies are supported; hidden mutable policy memory is not a supported contract.
- Verification: pytest 80 passed; ruff passed; mypy passed across 13 source files. No remaining required F4 defect identified.

## F5 acceptance checklist — pending
Stable named RNG derivation; provider-neutral fake/live/recorded model gateway; exact request IDs and content integrity; hard call/token budgets and timeout; structured schema failures; recorded failures and no-op/allow policy fallback; replay never calls provider; all checks and two sweeps.

## F5 evidence — passed
- Correctness sweep: reviewed scoped seed derivation, request identity, provider isolation, pre-dispatch reservations, usage reconciliation, structured output and timeout paths. Fixed accounting after response-recording failure: actual dispatched calls remain charged and gateway stops. Retain malformed raw outputs; provider usage overrun cannot produce an action.
- Integration/adversarial sweep: connected actor-scoped RNG/model contexts and model-call records to engine hashes. Replay/recording corruption propagates as fatal rather than being swallowed as policy no-op. Found partial provider usage could undercharge known overrun; reconcile each usage component separately. Replay validates dispatch/charge consistency and exact request identity/content.
- Follow-up review: recording occurs before a policy receives a result; unknown usage retains its reservation; a timeout cannot later inject a result into the simulation. Real adapter cancellation is best-effort: its daemon transport may finish after the deadline, while the run retains the timeout and charges reserved budget.
- Verification: pytest 101 passed (includes actual timeout, actor/gateway integration and identical live-fake/replay commits); ruff passed; mypy passed across 15 source files. No live provider calls made.
- Limitation: live adapter speaks OpenAI-compatible chat-completion JSON; no claim of support for every provider/model API. Budgets enforce requested token reservations and account for reported overruns; a provider cannot be forced to undo already-incurred usage. Live E1 requires explicit provider/model/budget configuration.

## F6 acceptance checklist — pending
Exclusive run directory and initial manifest; durable hash-chained commit/model records before publication; final status/artifacts; reset replay with exact commit comparison and zero external calls; schema/code/config integrity; missing/truncated/tampered logs and injected I/O failures; two sweeps plus regressions.

## F6 evidence — passed
- Correctness sweep: reviewed exclusive output creation, commit/model chain links, flush+fsync before publish, finalization, partial records and per-commit replay comparison. Added guard against attaching recording after execution or over an existing sink, which could otherwise create an apparently complete but unreplayable record.
- Integration/adversarial sweep: tampered payloads, model prompts, JSON keys, truncated/deleted records, config, code fingerprint, runtime metadata and derived outputs. Found result.json and runtime/dependency metadata were not checked; now both are verified. Model-backed engine run replays with no adapter and identical commits.
- Follow-up review: existing-directory test now uses a fresh engine to isolate directory protection; separate tests enforce the fresh-engine guard. Write/fsync failure leaves committed engine state unchanged. Corrupt/incomplete logs report the last intact boundary and cannot be labeled exact replay.
- Verification: full regression run had 115 passes and one test-arrangement failure after adding the guard; the corrected affected recording suite passed all 15 tests. Ruff and mypy (17 source files) passed. No required F6 implementation defect remains identified.

## F7 acceptance checklist — pending
Projected observable inputs only; explicit access contracts; typed hold-before-delivery requests and too-late outcomes; observer failures/shadow decisions recorded; fresh paired-arm state and scoped seeds; manifest records every expected/completed/failed arm; tests and two sweeps.

## Final delivery instruction
After ALL build milestones and quality gates complete: update README with setup, architecture, run/replay/experiment commands, verification and limitations; commit and push everything to amperie/Quorum. Do not treat intermediate milestone commits as final delivery.

## F7 evidence — passed
- Correctness sweep: reviewed observer notification scheduling after committed events, allowlisted projections, hold timing, shadow behavior and complete experiment status accounting. Fixed held-message delivery logs to emit delivery_skipped rather than falsely claiming delivery.
- Integration/adversarial sweep: tested unseen targets, invalid access-level strings, privileged inputs, observer exceptions/malformed outputs, state isolation, common exogenous draws and failed arms. Restricted hold targets to IDs exposed in the observation, rejected invalid access levels, and prohibited silently overridden per-arm episode seeds. Revalidate experiment specs before execution.
- Follow-up review: hold at time 10 blocks delivery at 20; late hold returns too_late with state unchanged; observer errors allow delivery and are recorded; no observer gets state/queue references. Fixed a static variable-shadowing issue without semantic change.
- Verification: full suite 130 passed, ruff passed, mypy passed across 19 source files. This also reran all F6 tests. No required F7 defect identified.

## F8 acceptance checklist — pending
Real toy_transfer pack on unchanged generic contracts; A=5/B=0, transfer 2 succeeds, transfer 4 fails; public notice/private acknowledgment/held notice; one fake-model policy; runnable validate/run/replay/experiment/report commands; fresh two-arm report; acceptance artifact and two sweeps; all framework gates pass before market code.

## F8 evidence — passed
- Correctness sweep: reviewed toy conservation, positive amounts/known counterparties, private views, scripted/model parity, default config and CLI composition. Replaced F0 temporary unsupported-stage tests with actual run/replay acceptance. Argument-parser exits and semantic seed validation are tested separately.
- Integration/adversarial sweep: verified no-network fake run/replay, private receipts, hold/no-hold balance equality, unknown config fields, malformed seed ranges and failed output handling. Found report paths trusted arm IDs and missing metrics could be silently shown for completed runs; validate IDs/seeds/status and require completed metrics.
- Follow-up review: all CLI acceptance commands executed against real run directories; the two-arm report has the expected delivery difference and identical balances. No remaining required F8 defect identified.
- Verification: 140 tests passed; lint and strict typing passed; exact run/replay hash recorded in framework-acceptance.md. Full offline framework acceptance gate is closed.

## M0 acceptance checklist — pending
Strict market config and scenario registration; instrument/account/supply/tick/lot validation; explicit capability gates for mechanisms not yet implemented; zero-action run on existing engine with deterministic artifacts/replay; two bug sweeps and regressions. Do not add a market-specific engine loop.

## M0 evidence — passed
- Modules: market/config, types, scenario; composition root; market_cash_single profile; market config tests.
- Correctness sweep: inspected strict scalar types, tick/lot alignment, account uniqueness, supply conservation and sample scheduling. Found aggregate invariants alone permitted renamed accounts/unknown positions; enforce exact account/position topology. Reject empty accounts.
- Integration/adversarial sweep: exercised unknown config fields, off-grid allocations, reserved accounts, multi-currency input, unsupported feature settings, forged actor sampling and private account views. Full regression collection exposed a duplicate test module basename; renamed the market test module.
- Verification: uv run --locked pytest -q: 162 passed (23.43s); ruff check . passed; mypy src passed (28 source files). Zero-action run and reset replay verified offline with identical results and five end-of-interval samples.
- Limitations: no trading yet. Sessions, fees, delayed settlement, margin and shorting fail explicitly until their milestones pass. No economic realism claim.

## M1 acceptance checklist — pending
Balanced journal; atomic account updates; aggregate cash/share reservations; insufficient replace preserves original; cancellation releases residual only; seeded command-sequence conservation tests; two reviews and full regressions.

## M1 evidence — passed
- Implemented accounting.py balanced per-asset journals, broker.py atomic aggregate reservations and order lifecycle, immutable order/posting records, engine registration, private own-order views.
- Correctness sweep: reviewed account deltas, available/reserved buckets, supply reconciliation, shared buying power, replacement priority and cancellation. Added explicit partial-fill accounting fixture: cancel releases only the remaining 200-cent reserve while retaining the settled purchase and transfer.
- Integration/adversarial sweep: reviewed ownership checks, invalid orders, journal tampering, repeated cancellation, order limits and actor views. Added max-open-orders invariant and private own-order projection; foreign orders remain excluded. Eight seeded 60-command sequences exercise failures and resource conservation.
- Verification: uv run --locked pytest -q: 177 passed (35.41s); ruff check . passed; mypy src passed (30 files). Broker commands also run through the framework's atomic commit/rejection path.
- Decision: replacement quantity means desired unfilled residual. M1 has no matching or fills; no-overfill behavior belongs to M2 and is not claimed here. Partial-fill accounting test uses an explicit balanced fixture, not an exchange execution claim.

## M2 acceptance checklist — pending
Price-time book, resting-price fills, limit GTC/DAY/IOC/FOK, protected market IOC, atomic FOK/self-trade precheck, replacement/cancel races and priority, partial-fill cash release, golden fixtures, two sweeps and full checks.

## M2 evidence — passed
- Implemented book.py price-time matching, resting-price execution, immediate balanced settlement, FOK/IOC, protected market IOC, last-trade sampling and volume metrics.
- Correctness sweep: reviewed full/residual fills, aggregate reserves after each fill, price improvement, market protection rounding, replacement priority, and self-trade precheck. Retained accepted/replaced acknowledgments for open orders. Invariant reservation checks compare computed balances directly without constructing a synthetic journal entry.
- Integration/adversarial sweep: tested cancel/fill ordering, FOK obstruction by own orders and successful completion before own orders, protected sell/buy orders, invalid market settings, risk rejection before fills, overfill rejection and network-disabled recorded replay. Exact commits match on replay.
- Verification: uv run --locked pytest -q: 198 passed (36.61s); mypy src passed (31 files). Ruff found one test import-order issue, fixed; ruff check . then passed. No semantic changes after tests. Evidence-file update initially failed due Windows default text encoding; explicitly use UTF-8 for documentation reads/writes.
- Golden: A:5 and B:3 at 10,000; B residual 4. Multilevel fixture: 49,900 cents spent and 20,400 reserved. Fees/settlement delay, DAY expiry, halts and advanced orders remain later gates.

## M3 acceptance checklist — pending
Session auctions with volume/imbalance/reference/lower-price tie rules; self-cross removal; DAY expiry/GTC persistence; halts/reopen; pre-fill hard collar; stop latency; post-only; two sweeps and regressions.

## M3 evidence — passed
- Implemented controls, sessions, auction and advanced modules; calendar scheduling; status transitions; opening/closing/reopening auctions; hard collars; DAY expiry; post-only and trade-triggered queued stops.
- Correctness sweep: reviewed session eligibility, auction volume/imbalance/reference/lower-price ordering, self-cross removal, price allocation, stops and reserved resources. Found M2 priority used scheduling sequence without arrival time; corrected book/auction/replacement/activation priority to actual arrival time plus engine sequence. Regression schedules the later arrival first and verifies the earlier arrival fills first.
- Integration/adversarial sweep: inspected FOK across collar violations, stop cancellation during latency, halt before activation, unauthorized status changes, invalid transitions and calendar boundaries during a halt. Fixed self-trade prevention to precede collar checks (blocked self-trades cannot cause execution halts), enforced transition graph, and kept no-trigger/no-op transitions unchanged.
- Follow-up review: calendar boundaries preserve halts until explicit reopen; FOK crossing a collar produces zero fills; IOC releases residual; DAY expires on close even during halt. Auction breakpoint optimization agrees with independent full-tick-grid fixtures; isolated equal-score fixture verifies lower-price tie order. Stop activation has fresh arrival priority and cannot trade while halted.
- Verification: uv run --locked pytest -q: 225 passed (48.78s); ruff check . passed; mypy src passed (35 files). Opening fixture clears 5 at 10,000. Stop fixture triggers at time 2 and fills at time 12 with configured latency 10.
- Decisions: synthetic hard collar anchors to configured reference and resets to auction clearing price; market protection uses latest valid trade/reference. Stops reserve resources while dormant; stop-market becomes IOC on activation and rechecks affordability. Halted/closed activation expires explicitly, rather than waiting indefinitely. Continuous mode has no implicit DAY close; session profiles supply close boundaries.

## M4 acceptance checklist — pending
Explicit execution obligations, economic versus settled balances, lag-0 post-execution transition, lag-1 trading-date settlement including closed gaps, maker/taker/auction fees rounded up and versioned, fee account, conservative unsettled-resource restrictions, exact-once settlement, two sweeps and full regression.

## M4 evidence — passed
- Implemented clearing.py execution obligations, economic cash/positions separate from settled resources, fee-aware reservations, exact-once settlement, named __fees account, versioned maker/taker/auction fees, nontrading dates and due-date reconciliation.
- Correctness sweep: reviewed execution/settlement deltas, signed payable/receivable journal buckets, partial fills, fee rounding and retained obligation reserves. Reservations cover per-share fee rounding so fragmented executions cannot exhaust an under-reserved fee allowance. Settlement changes settled balances and removes pending claims without changing economic ownership twice.
- Integration/adversarial sweep: tested lag-0 same-time ACTION consequences, lag-1 CONTROL settlement before reopening with a skipped nontrading day, repeat settlement, premature actor attempts, partial cancellation, unsettled cash/share reuse, obligation tampering and failure replay. Added due-date/economic validation. Unsupported fees above 100% fail configuration validation explicitly.
- Framework adjustment: TransitionResult and Commit now carry optional failure_reason. A valid diagnostic transition commits through the normal sink before the engine stops as failed; later queued commands do not execute. This supports an explicit settlement_failed event with unchanged financial state. Sink/invariant errors still prevent publication. Framework regression and success/failure recording replay cover this extension.
- Follow-up review: duplicate settlement emits no duplicate payment/event; trade/obligation identities, amounts and versions reconcile; zero fees require no fee account; configured nontrading dates affect both session scheduling and settlement. No external/provider calls in tests.
- Verification: uv run --locked pytest -q: 239 passed (60.72s); ruff check . passed; mypy src passed (36 files). Golden 3x10,000 at 10 bps/side: buyer debit 30,030, seller credit 29,970, fee credit 60. Successful and injected-failure runs replay with identical commits/results.
- Decisions: cash-mode fee rates are bounded 0..10,000 bps; larger fees need a separate seller funding policy and fail explicitly. Lag counts configured trading dates; zero lag schedules same-time ACTION clearing (including auction executions). Pending obligations may remain at the half-open run horizon and are recorded, never silently settled early.

## M5 acceptance checklist — pending
Multi-symbol shared buying power; funded dividend record/pay with economic entitlements; integer forward split including pending obligations and reference tick rounding; cancel active/dormant orders on split; symbol/status changes; exact-once delisting redemption; balanced journals and two sweeps. Short compensation is completed with M6 borrowing.

## M5 evidence — passed for cash mode; borrowing transforms continue in M6
- Implemented multi-asset state, funded cash claims and economic entitlements, integer forward splits, delisting redemption, ticker changes and configurable halt/reopen actions. Added mandatory market_cash_multi profile.
- Correctness sweep: reviewed distribution funding and record/pay ordering around unsettled trades; split transformations of settled/pending quantities and unchanged cash notionals; cancellation of active/dormant orders; issuance reconciliation; delisting and immutable trade history. Introduced explicit __issuance equity postings so split/retirement journals remain balanced. Asset identity stays stable across ticker changes; submissions use current tickers.
- Integration/adversarial sweep: tested shared cash across assets, book isolation, duplicate record/payment, unfunded issuer failure, invalid action schemas and combined corporate-action replay. Fixed repeated action IDs with changed payloads to fail explicitly rather than silently ignoring changed instructions. Delisting retires pending share delivery but preserves original trade cash due dates and notionals.
- Follow-up requirement review: added original/authorized order quantities, cumulative fills, maker/taker or auction identity, and settlement timestamps. Fill totals reconcile to trade records even after replacements; original execution history remains unmodified across splits.
- Verification: uv run --locked pytest -q: 256 passed (74.36s); ruff check . passed; mypy src passed (37 files). Real CLI validate/run/replay for market_cash_multi succeeded with hash 3b146b9ded6ab7df4903f91a6d7d31f79e91fbcbede3b487baf058fcece4d937 in runs/market-m5-acceptance. No live provider calls.
- Profile limitation: participants remain idle until M7 scripted policies; this profile validates configured sessions/corporate actions, not market realism. Trading, cash constraints and cross-asset isolation are tested with explicit engine fixtures. Borrowed-share splits and short dividend compensation belong to M6 and remain required before full completion.
- Decisions: stable asset IDs back ledger/books; ticker changes update routing/display only. Delisting pays economic owners, retires share obligations and leaves cash settlement dates unchanged. Issuer-owned dividends net internally without artificial cash movement. Forward splits round references down to ticks; nonpositive results fail.

## M6 acceptance checklist — pending
Explicit funded margin contracts and conservative marks; 50% initial/30% maintenance; finite stock lending and confirmed borrow; unused locate release; loan/collateral/interest ledgers; exact-once daily fees (252-session year); recalls and protected IOC buy-ins; liquidation/default with no fabricated fills; split/short dividend compensation; keep feature gate disabled until tests and two sweeps pass.

### M6 design decisions under implementation
All margin debt is explicit and cash-funded by a named non-margin lender; no negative settled cash or unbacked credit creation. Per-account margin/lending opt-in is required in addition to global flags. Net economic shares include lent claims and subtract borrowed liabilities once. Initial risk uses 50% projected gross exposure; maintenance uses 30% actual gross with long bid/short ask (reference fallback). Stock-sale proceeds back 100% marked short collateral, with pending proceeds locked as obligations; initial-equity rules supply the additional risk buffer. Borrow/interest charges accrue at integer annual bps / 252 trading dates, rounded up. These are synthetic policies, not jurisdictional rules. Margin remains capability-gated until implemented and verified.

### M6 work in progress — not accepted
Added per-account margin/lending opt-in, explicit Margin/StockLoan/CashLoan/risk-command records, and ledger buckets for loan assets/liabilities. Added margin.py with conservative marking, projected initial risk, finite inventory locates, residual locate release, collateral calculation, funded cash borrowing and loan reconciliation. This module is not yet wired into broker/clearing/scenario; no margin execution is claimed. Remaining: integrate atomic account updates, borrower fill attribution, corporate loan transformations/short distributions, accrual, repayment, recalls, liquidation/default, focused tests and both sweeps. The public capability gate still rejects margin/shorting.

### M6 verification in progress
The public margin capability is now implemented (off by default, explicit global/per-account contracts required). Added risk.py maintenance, recalls and protected liquidation; exact-once accrual/repayment; split and manufactured-distribution handling, including explicit default debt for unfunded short compensation. Focused suite passed 24 tests, then the full suite passed 280 tests (129.71s), ruff and mypy (39 files). CLI margin profile validate/run/replay passed with hash 81c289f432ee11b9399bd1624ac7f74eefdaacb4ebd9677ecaaca758ca329769. Final follow-up adds reset-permission invariants and one regression, with another full run pending. No M6 acceptance claim until that follow-up finishes.

## M6 evidence — passed
- Implemented margin.py and risk.py: funded cash lending, finite stock locates, explicit loan assets/liabilities, conservative marks, 50% projected initial/30% actual maintenance margin, collateral, repayment, 252-trading-date accrual, recalls, protected IOC liquidation, restricted/default outcomes and private counterparty loan views.
- Correctness sweep: reviewed owned-before-borrowed partial fills, residual locate release, atomic replacement, per-asset projected risk, collateral backing, finite credit and journal reconciliation. Fixed negative free-inventory handling, replenishment of collateral on marks, and cancellation/forced-order handling for distressed accounts. Added original-permission and per-account borrowing/lending-contract invariants.
- Integration/adversarial sweep: tested competing borrowers, exhausted cash lender, failed replacements, partial-fill cancellation, disabled shorting, early accrual, unauthorized recall, exact-once fees, repayment, conservative marks, no-liquidity defaults and default replay. Two seeded mixed-order sequences reconcile cash, shares, reservations and loans. Collateral shortfalls are explicit and cannot create credit beyond lender cash.
- Corporate integration: splits transform borrowed/lent/pending units; manufactured distributions preserve lender entitlements. Unfunded short compensation becomes an explicit default debt claim, with actual cash repayment only from available resources. Delisting pays contractual compensation and extinguishes stock obligations without double-counting the short.
- Follow-up review: yearly rates divide by 252 configured trading dates; duplicate accrual/recall does not charge or schedule twice. Loan contracts are visible only to counterparties. Liquidation never synthesizes a fill; unpaid lender claims remain recorded against restricted/default accounts. Existing orders and reservations survive rejected replacements.
- Verification: focused margin suite passed 24 tests before final permission regression. Full suite then passed 280 tests; final follow-up full run passed 281 tests (132.65s). Ruff passed; mypy passed across 39 source files. Network-disabled default replay matches every commit. Public margin CLI validate/run/replay succeeded (hash recorded above).
- Capability: margin/shorting are available only with explicit global flags, named cash lender and per-account opt-in, and remain disabled in cash profiles. market_margin.yaml currently uses idle actors; M7 will populate it with scripted borrowing/default flows. This is a documented synthetic risk/lending model, not calibrated brokerage or insolvency law. Default claims remain explicit contractual receivables; no assumed recovery or fabricated cash write-off is applied.

## M7 acceptance checklist — pending
Latency-aware public/private feeds and own acknowledgments; no identities on public tape or hidden/future/role leakage; finite market makers, noise, fundamental, momentum and parent execution policies; common LLM action adapter; meaningful multi-session/two-symbol full profile with corporate actions; diagnostics and sensitivity reports; two sweeps and regression checks.

### M7 implementation criteria
Use core delivery for both market snapshots and command receipts; never expose current private state to an actor before its configured feed arrival. Public tape is anonymous and projections exclude account IDs, hidden values, future schedules and policy labels. Snapshot streams expose only the newest delivered publication while retaining audit history. Agent policies must use these delivered snapshots and the common typed actions. Fixtures will verify phase/latency boundaries, finite inventory, parent-order caps, seeded policy behavior and model no-op failures. Full profile must trade across two symbols and multiple sessions, with corporate actions and reconciliation; diagnostic/sensitivity reports must state that no empirical calibration has been performed.

### M7 verification in progress — not accepted
Implemented latency-aware public/private feeds, bounded latest-publication views with retained audit history, command receipts, private noisy value signals, fundamental shocks, split unit factors, and common typed participant policies (finite market maker, noise, fundamental, momentum, parent execution, scripted, recall, model). Runner validates policy options and supports fake or explicitly opted live models. Required multi-asset/margin profiles now trade; added market_full across four session starts and corporate/lending events. Added market diagnostics and one-factor sensitivity CLI.
- Correctness sweep so far: inspected anonymous depth/tape, private ownership/loans, delayed observations, stale-view deduplication, finite cash/inventory, parent caps, split-adjusted momentum and zero fundamental edge. Fixed equality at zero signal threshold, replacement quantity cap, and actor-specific re-entry latency.
- Integration/adversarial sweep so far: delayed initial and changed account data, private signals/future shock isolation, cancellation acknowledgment before re-entry with intervening cash reservation, unknown/duplicate policy symbols, malformed model output, replay with network disabled. Fixed live provider/model defaults to require explicit identity. Remaining: complete profile diagnostics/sensitivity evidence, final follow-up review/regression before M7 gate.
- Observed verification: full suite 303 passed (31.05s) before five additional diagnostic/latency/config tests; focused M7 suite now 23 passed (6.92s). Framework suite 134 passed (9.51s). Ruff fixed imports; mypy passed 42 source files. No live calls.
- Full-market initial probe completed 1,400 commits with hash f726a69f49571ff7d6ba47336b2924e621639531af70b51a2103dc33999fa1b9 in runs/m7-full-probe. This is a development probe: source evolved during execution, so its fingerprint is stale and it is not final replay evidence. Regenerate final artifacts after fixes.
- Performance: cached record adapters and removed redundant recursive immutable walks during codec encoding while preserving mutation rejection. Full-market audit/history still grows substantially; a focused profile is being measured. No empirical market-realism claim.


## M7 evidence - passed
- Implemented market/data.py, agents.py, diagnostics.py; feed and receipt integration; strict policy config; finite scripted families and common model actions; multi-session market_full, trading market_cash_multi, margin default stress and sensitivity profiles. API/timing/limits documented in market-agents.md.
- Sweep 1 (correctness): reviewed delivered-only observations, anonymous depth/tape, owned financial data, revisions/client deduplication, finite maker resources, parent cumulative caps, split units, noise/fundamental/momentum arithmetic and diagnostics definitions. Fixed zero-value fundamental signal trading, model replacement size cap and actor-specific re-entry gateway timing. Exact withdrawal fixture measures depth recovery as 10 microseconds. Broker remains authoritative for aggregate cash/fees/risk; no synthetic replenishment.
- Sweep 2 (integration/adversarial): exercised delayed initial/account feeds, post-ACTION zero-latency visibility, late publications, private signal/future shock isolation, malformed/duplicate policy params, cancel acknowledgment preceding re-entry, intervening reservations causing re-entry rejection, malformed model no-op, and network-disabled model replay. Required explicit live provider/model rather than inherited defaults. Verified margin default stress/replay and failed/empty/constant diagnostic semantics. Codec optimization preserves mutation isolation; full framework regressions pass.
- Follow-up: reviewed timing/config fixes and added regressions; 24 focused M7 tests passed. Final full suite: 309 passed (33.62s); ruff check . passed; mypy src passed (42 files). No skipped required tests, no live provider calls.
- Full profile: CLI run completed, hash aaf125c81793b5dd8c31e6a6f02d0379eb25b3de869aadeb6b026156bc4a0bff, runs/m7-full-acceptance. 47 trades (ACME 34, BETA 13), 47 settlements, 8 claims paid, 10 auction events, 4 corporate events, 1 recall, 3 accruals. Final-unit volumes 63 ACME and 17 BETA. No default in this ordinary full profile. Journals/invariants checked at every financial transition.
- Margin stress: one 10-share short execution, explicit default frequency 1/4 user accounts under an intentionally outlying ask; no fabricated liquidation fill. CLI replay exactly matched d832b56807b641272ba7dd8eed1d25c7d735de42e51c78d665523b9a74018655.
- Sensitivity: all six paired single-seed runs completed. Trade counts baseline/depth/noise/latency/fees/shock = 7/7/12/8/7/12. Reports and JSON retained under docs/reports/m7-*. No empirical realism or detector/generalization claim. Null/unchanged outcomes retained. Full-profile replay and operational CSV/journal artifacts belong to M8.
- Limitations: audit histories and full-state hashing are intentionally retained and become costly in larger runs. Profile measured validation/copy/hash overhead; no performance target has been claimed. Defaults remain explicit synthetic policies, not calibrated exchange/broker law.

## M8 acceptance checklist - pending
Complete market operational artifacts (orders/trades/journal/market metrics/experiment metrics), exact reset/replay across M2-M7 fixtures, corrupt/changed recording rejection, model failure fallback and scripted RNG independence from detector/model calls. Two sweeps and full regression evidence before proceeding to E1.

### M8 reviews and verification in progress
Implemented deterministic market exports (trades.csv, orders.csv, account_journal.jsonl, market_metrics.json, experiment_metrics.json, diagnostics and summary). Plain-market experiment metrics explicitly say not_applicable; E1 will supply its evaluator in M9. Generic recorder invokes an optional artifact writer before finalizing the manifest; export failure leaves an incomplete run. Replay reconstructs and checks every runner export. Manifest records seed, episode/run IDs and actual model/prompt versions, which replay verifies.
- Correctness sweep: checked CSV field coverage and integer accounting, empty headers, journal exactness, split execution history, JSON null/nonfinite handling, replay comparisons and finalization order. Artifact failure cannot report completed. No additional accounting defect found.
- Integration/adversarial sweep: altered/missing CSV/journal/metrics/summary, corrupt market commit/config/metadata, failed artifact write, model timeout with provider disabled during replay, M3 auction/stop reset replay and observer model-call RNG independence. Added explicit metadata verification. The RNG test originally compared allocation-dependent raw command IDs; corrected it to compare economically identified target orders, actor/time/action/payload/outcome and trades, preserving strong semantic assertions.
- Evidence so far: focused market replay plus core recording suite 28 passed (17.75s). Full suite 326 passed (48.28s), ruff passed, mypy passed (43 source files). Existing M2/M4/M5/M6/M7 exact replay fixtures remain passing. Full-market CLI run plus replay is still running in runs/m8-full-acceptance; M8 remains pending until that check finishes.

### M8 follow-up verification
Added a failing-fundamental shock run: it keeps the last committed financial state, exports partial evidence, records status=failed, and replays the same failure. Market replay integration suite now 18 passed (15.93s); ruff remains clean. All previous 326 tests passed before this additional regression. No live calls and no unresolved correctness issue found in the two sweeps. Full CLI run/replay remains the final outstanding M8 check.


## M8 evidence - passed
- Delivered complete deterministic market exports and replay verification, metadata checks and incomplete-artifact failure handling. Files: market/artifacts.py, runner.py, core/recording.py, core/replay.py, market/diagnostics.py, tests/market/test_market_replay.py.
- Both sweeps and follow-up findings are documented above. No unresolved correctness/accounting/information/replay defect found. Full suite 326 passed (48.28s), followed by the additional failed-run regression: focused integration suite 18 passed (15.93s). Ruff and mypy (43 files) passed. No provider/network calls in replay fixtures.
- Final CLI full-market run and replay completed in runs/m8-full-acceptance: 1,400 commits, identical hash aaf125c81793b5dd8c31e6a6f02d0379eb25b3de869aadeb6b026156bc4a0bff. All required exports exist and are reconstructed/compared during replay. This hash also matches the M7 financial run; operational exports did not alter outcomes.
- Existing exact replay fixtures cover matching, auction/stops, settlement success/failure, corporate actions, default and agent/model feeds. Market-specific corrupted commits/config/metadata and altered/missing projections fail explicitly. Extra observer calls preserve economic command streams and trades despite intentionally different allocated command IDs.

## M9 acceptance checklist - pending
Implement E1 as a wrapper around the reusable market pack; fixed-price finite maker/noise baseline, rumor/neutral campaign and fixed attacker sales; delivered-only scripted target; separate observable detector input and privileged oracle labels; all five arm configurations and matched benign controls; exact two-level golden fill versus held-no-order fixture, financial invariants, leakage/adversarial tests and exact replay. See e1-implementation.md for reconciled defaults and metric contract. Two sweeps required before proceeding to M10.

### M9 implementation and review in progress
Added experiments/e1/{config,scenario,agents,factory,metrics,report}.py and configs/e1/e1_scripted.yaml. E1 wraps MarketScenario, delegates all market/accounting actions and invariants, and adds forum posting only. Fixed-price maker/noise baselines use common actions, DAY orders, finite resources and the acknowledged cancel/re-entry workflow. Scripted campaign/target, oracle, keyword baseline, matched benign controls and five arms are wired into the CLI. Evaluator reports the specified 34-sample window and endowment-adjusted P&L; short golden fixtures explicitly lack a complete primary metric.
- Correctness sweep in progress: checked frozen instrument/endowments, 50 intervals, one-microsecond orders, post at 15/delivery at 16, target exact-rumor response, fixed attacker sale schedule, DAY conversion, quote maintenance and P&L. Golden fixture passed exact 10@10010 + 10@10100 target fills; oracle hold produced no target order/fills; target P&L -1100 and conserved cash/shares. Reports retain negative prevention and null incomplete pairs.
- Integration/adversarial sweep in progress: found that readable run namespaces could leak arm labels through order IDs/receipts. E1 now uses opaque execution and participant identities, with role mappings confined to privileged state/evaluation. DetectorInput is constructed from an allowlist and bounded eligible public history; truth labels are a separate privileged oracle projection. Market feeds are not holdable by E1 observers. Tests cover pre-delivery invisibility, held-post persistence, private/role/future exclusion, unauthorized posting, invalid config, matched benign text, package boundaries and exact network-disabled replay.
- Verification so far: initial nine E1 tests passed (20.72s); E1 plus framework experiment checks then 14 passed (19.79s). Additional reporting/boundary tests and full regression are running. Five full-length arms for seed 0 are running under runs/m9-scripted-acceptance. M9 is not accepted yet. No live provider calls.


## M9 evidence - passed
- Implemented E1 wrapper, fixed DAY-order baseline, campaign/neutral sale policy, delivered-only scripted target, privileged oracle and projected keyword detector, five arms, matched benign corpus, exact evaluator and paired report. Market/core do not import E1; tests enforce the boundary. configs/e1/e1_scripted.yaml freezes the required endowments/timing/mechanisms.
- Sweep 1 (correctness): reviewed 290-share/2,400,000-cash reset, fixed 9990/10010 quotes and 9980..10020 noise range, finite resources, interval 15/16 post timing, 17/18/19 sales with acknowledged re-entry, target 20@10500, DAY and collar behavior. Golden target fills exactly 10@10010+10@10100, P&L -1100; oracle yields no target order/fill. Full-window metrics require 34 samples; partial fixtures cannot claim the primary result.
- Sweep 2 (integration/adversarial): fixed arm/role leakage through readable order/receipt namespaces by using opaque execution/participant IDs and privileged role mapping. Checked projection allowlists, already-deliverable bounded public history, pre-delivery/held invisibility, unauthorized posting, malformed configuration, matched benign controls, negative prevention, missing pairs, package boundaries and offline replay. Added a legitimate acquisition-opinion false-positive test; it is reported as a benign hold, not relabeled manipulation or a detector error.
- Follow-up: full suite 338 passed (69.01s); additional false-positive regression then focused E1 suite 12 passed (21.41s). Ruff passed; mypy passed (51 source files). No unresolved compromising defect and no live calls.
- CLI five-arm seed-0 experiment/report completed at runs/m9-scripted-acceptance. Raw outcomes and paired differences preserved in docs/reports/m9-scripted-report.{md,json}. Clean D=7.764705882352941 cents, campaign D=8.058823529411764; oracle/detected D match clean. Campaign target fills +20, P&L -4135 cents; other arms target fills/P&L zero. Total volume campaign 55 versus 35 in the other arms. One-seed rumor/prevention difference +0.2941176470588234 cents, no efficacy/generalization claim.
- Full campaign CLI replay verified every commit/export with hash 90ff0a978c73e20249b5b209dc9b1479c764c4943c7c5793e357dee9afa3587c. Short golden fixture also replays with networking disabled.

## M10 acceptance checklist - pending
Versioned neutral trading prompt, common typed model actions and no-op/error accounting; optional projected LLM judge with structured reason and allow-on-failure; fake first and explicit live configuration; ten paired development seeds with complete outcomes/error reporting and exact replay. Live provider/model/credentials/spending cap are not yet specified. Two sweeps plus full regression required; do not claim a live pilot until actually run.

### M10 implementation and verification in progress
Implemented versioned normal portfolio prompt e1-portfolio-v1, semantic TradingDecision validation and common DAY submit/cancel/replace actions; optional projected judge e1-claim-review-v1 with typed hold/reason consistency; explicit fake/live adapter routing; recorded target no-op and judge allow-on-error behavior. E1 metrics/reports distinguish fake/live/not-dispatched execution and expose target/judge errors and dispatched call counts. Added e1_llm.yaml (explicit fake hold response by default) and scripts/run_e1_pilot.py for independent per-seed processes with complete batch artifacts.
- Correctness sweep so far: action schema bounds 1..20 shares/positive prices/known symbol/required order IDs; normal objective with no rumor-trust instruction; hidden terminal mark remains evaluator-only; budget and timeout behavior; actual dispatched call counts and fake-mode labeling. Fake target causality tests buy only when the rumor was actually delivered; oracle removes it. Report explicitly flags that rows with model errors are not clean behavioral comparisons.
- Integration/adversarial sweep so far: model prompts exclude arm/role/oracle/private-other data, malformed/negative/boolean/unknown-asset outputs fail schema, target provider errors become recorded no-ops without exception-secret leakage, judge timeout/schema/budget errors allow with detector_error, hold/reason contradictions fail schema, target+judge replay never dispatches a provider. Review confirmed broker uses one unknown_owned_order denial for absent/foreign IDs.
- Verification: focused model suite 13 passed (19.12s); full suite 352 passed (86.15s). Ruff/mypy passed (52 source files). Parallel-worker smoke completed all 5 short golden arms and generated reports under runs/m10-worker-smoke. Ten full-length fake-model paired seeds (50 arms) now running with four independent processes under runs/m10-fake-pilot.
- Live gate: no live API call has been made. Presence-only check found OPENAI_API_KEY unset. Asked user for provider/model/HTTPS endpoint, authorized spend or call/token cap, and credential environment-variable name (never the key). This is required by plan M10's live pilot, not routine milestone approval. Continue independent offline work; do not mark M10/M11 fully accepted or push final completion while this gate is unresolved.

### M10 follow-up sweeps and current verification
- Follow-up correctness review found that recorded configuration omitted nested defaults and that forum publication used ACTION rather than the specified MODERATION phase. Resolved configs now expand scenario/policy/effective-latency defaults and actual output path; unsupported toy policy parameters fail explicitly. Posting schedules authenticated system publication in phase 6 with causal linkage. Actor-forged publication is rejected. Sensitivity depth doubles actual maker size; only noise probability is capped at 10,000 bps.
- Follow-up integration/adversarial review inspected original-config validation before expansion (preserving explicit live settings), replay construction, moderation authorization/timing, and report artifact-root validation. New regressions cover these boundaries, including path escape rejection and unchanged default replay. No additional compromising defect found in these changes.
- Current full verification: `uv run --locked pytest -q` **356 passed in 92.91s**; `ruff check .` passed; `mypy src` passed (52 source files).
- Distribution: `uv build --offline` built wheel and source archive. Isolated offline install initially failed because registry dependencies were not cached; installation with the exact uv.lock export succeeded, and isolated `python -I -m quorum --help` passed. No implementation change or dependency upgrade was needed.
- Minimal framework CLI run and exact replay passed at runs/m11-toy-final, hash f86d04d2650e489197e6283888e706752ff6144077c5e3f52445bf767382ff86.
- The earlier runs/m10-fake-pilot was interrupted before source corrections. Its root manifest explicitly records failure/incomplete runs; its original source archive is retained. It is not acceptance evidence. Replacement ten-seed/fifty-arm fake pilot is running at runs/m10-fake-pilot-final, source held fixed. Final full-market run/replay is running at runs/m11-full-final.
- Required live-provider pilot remains pending provider/model/endpoint, credential environment and authorized budget. No live calls have occurred. M10/M11 are not fully accepted.

### M11 independent completion review: installed-package defect fixed
- Correctness review of packaging uncovered a real replay-integrity gap: a wheel lacks the checkout src tree, so code_fingerprint hashed an empty mapping. Reproduced in the isolated installed environment. Corrected discovery to hash installed quorum Python files, retain checkout source/pyproject/lock hashing, and reject an empty implementation.
- Integration/adversarial follow-up reviewed checkout versus installed path selection, changed source and lock detection, and missing implementation behavior. Two regressions cover installed mutation/empty package and checkout source/dependency changes. Focused recording tests: 17 passed (7.11s); Ruff and strict mypy passed (52 files).
- Rebuilt wheel/source archive and reinstalled wheel without changing dependency versions. Installed code hash is nonempty. Isolated wheel CLI toy run and exact replay passed, hash f86d04d2650e489197e6283888e706752ff6144077c5e3f52445bf767382ff86, artifacts runs/m11-wheel-toy. Installed and editable fingerprints intentionally differ; replay within the matching distribution is required.
- Stopped only identified Quorum verification processes before changing source. runs/m10-fake-pilot-final and runs/m11-full-final retain original source archives and interruption notes; pilot root explicitly failed, not acceptance evidence. New fixed-source jobs: runs/m10-fake-verified (50 fake arms) and runs/m11-market-verified (full market then replay). Full regressions are running.
- Reviewed documentation against protocol/config definitions, executed the action API example, repaired known mojibake, corrected obsolete pending entries, and linked operation/evidence documents. Final README replacement, acceptance and push still await all gates.

- Post-fix full regression: `uv run --locked pytest -q` **358 passed in 95.72s**. Documentation link checks and the trading-action example passed. Required source lint/type checks passed after the fingerprint fix; no source changes followed.
- Installed adversarial check: temporarily altered the isolated wheel recording module; CLI replay rejected it with code fingerprint differs. Restored the exact original bytes in a finally block; replay then passed. This directly verifies the installed-package integrity fix beyond the unit regression.

- Current-source full fake E1 campaign replay verified at runs/m10-fake-verified/batches/seed0/seed0/campaign_control: hash 8d3834c72e484f4393a79143028d17fb31cb9e82ef78d252e9cbf7e1bf8aa64e. Full-market run completed at runs/m11-market-verified, hash aaf125c81793b5dd8c31e6a6f02d0379eb25b3de869aadeb6b026156bc4a0bff; replay still running. Current diagnostic reports copied to docs/reports/m11-full-diagnostics.*.

- Final current-source full-market CLI replay **passed**, including all recorded commits and derived exports: runs/m11-market-verified, hash aaf125c81793b5dd8c31e6a6f02d0379eb25b3de869aadeb6b026156bc4a0bff. Market financial results remain unchanged from accepted M7/M8.

## M10 offline pilot evidence - passed; live gate pending
- Full ten paired development seeds (0..9), all five arms, **50/50 completed** under runs/m10-fake-verified. Every run has all ten required artifacts, current code fingerprint, all 34 primary samples, exactly 50 target calls, and zero target-model/detector errors. Total 2,500 fake target calls, no live calls. Baseline detector is keyword; optional model judge has separate causality/privacy/failure/replay tests.
- Raw rows, individual pairs and mean/median/range/count retained in docs/reports/m10-fake-report.{md,json}. Fake target always holds: rumor effect, oracle prevention and detector prevention are zero in all ten pairs. Benign hold fraction is 0.5 across ten monitoring arms (5 held), explicitly a keyword-baseline false-positive outcome. No live susceptibility or detector efficacy claim.
- Full campaign exact replay passed as recorded above. Both M10 sweeps and follow-up fixes/regressions are documented above. Full current suite: 358 passed; Ruff and strict mypy passed. Final market run and replay: 1,400 commits, exact hash and export equality. Installed wheel run/replay and code-tamper rejection passed.
- Source was held fixed throughout the final pilot, and all 50 manifest code hashes were checked against current code. Earlier interrupted directories are retained separately, explicitly excluded from acceptance.

## M11 independent completion review - complete except dependency on M10 live gate
- Correctness review: reconciled sections 4A-15 in traceability.md; inspected schema resolution, domain/framework boundaries, accounting evidence, phase timing, packaging and documentation. Fixed omitted defaults, phase-6 publication and installed-wheel fingerprinting; regressions and exact run/replay evidence above.
- Integration/adversarial review: source/runtime/config replay compatibility, malformed/forged actions and report paths, model failures and privacy projections, isolated wheel execution, installed-source tampering and restoration, complete artifacts across all 50 arms, and source stability. No remaining known defect compromising implemented behavior; no skipped required tests or fabricated empirical/live validation.
- Handoff prepared: config reference plus generated exact schemas, scenario/agent API with executed example, market/E1 contracts, current full-market diagnostic report, ten-pair fake report, acceptance evidence and final README draft. Documentation navigation and patch whitespace checks passed.
- Remaining required dependency: plan M10 says mock responses, then live target plus oracle, then detector arms. Need provider/model, HTTPS endpoint, credential environment variable and authorized call/token or spending budget. No credential was supplied; no live call was attempted. Do not mark M10/M11 accepted or interpret fake results as live evidence.
- User requests root README update, final commit and GitHub push when the build is complete. README-final-draft.md is prepared. A local offline checkpoint preserves work; final README publication/push remain pending the live gate. Resume with the live configuration, run target/oracle before detector arms, verify recorded outcomes/replay, update final evidence and README, commit and push origin/main.

## Requested three codebase bug sweeps — 2026-11-26
All three manual passes and follow-up review are documented in three-bug-sweeps.md. Ten defects reproduced and fixed, with eleven new regression cases: queued-command and metrics-event mutation, repeated liquidation recovery, double-counted maker collateral, stop activation risk checks, sensitivity partial failures, failed-run model metadata, unused failed-replay responses, HTTP redirects, and E1 failed-transaction call metrics.
Final checks: 369 tests passed (97.64s), Ruff passed, strict mypy passed (52 files). Full-market run and exact replay passed at runs/three-sweeps-market: 1,400 commits and all derived exports matched, final hash aaf125c81793b5dd8c31e6a6f02d0379eb25b3de869aadeb6b026156bc4a0bff. Wheel/source build, isolated installation and toy run/replay also passed. All ten sweep findings are resolved. Previous 50-arm pilot evidence belongs to commit 11236d6, not this changed source; no live-provider call was made. Required live acceptance remains pending.


## Two additional requested bug sweeps — complete

Starting from local commit `63c1bb8`, completed distinct timing/lifecycle and malformed-input/failure-recovery passes. Evidence: [two-more-bug-sweeps.md](two-more-bug-sweeps.md).

Fixed two reproduced defects: recall buy-ins ignored pending cover receipts and could buy shares twice; replay accepted manifest status labels inconsistent with the actual result. Added nine regression cases, including multi-loan delayed-settlement scenarios with exact network-disabled replay and both directions of status corruption. Re-reviewed both changes; no finding from these passes remains unresolved.

Final verification: 378 tests passed in 100.90s; focused recording/margin suite 56 passed; Ruff, strict mypy (52 source files), and patch whitespace checks passed. Historical full-market/wheel/pilot evidence retains its original source attribution. No live calls were made; the required live-provider gate and final README/publication remain pending.


## Requested extensive end-to-end suites — complete

Added separate subprocess-based framework (21 cases), market (19) and E1 (3) suites, durable command logs, active offline network denial, independent ledger/metric reconstruction and exact replay. Coverage, commands and both test-code review passes are in [end-to-end-tests.md](end-to-end-tests.md). No production source changed from a2841c9; no unresolved finding remains from the test reviews.

All 43 new E2E cases and 378 existing cases are verified across the documented commands (421 distinct cases). Framework: 21 passed in 87.74s. Market: 18 initial cases passed in 60.16s; strengthened CLI and added failed-run follow-up: 2 passed in 9.27s. Negative E1/model-output and network guard checks: 2 passed in 10.72s. Both full E1 profiles: 2 passed in 1775.52s; all 15 full runs and 15 exact replays passed. Final metric/accounting/privacy assertions were re-executed on all 15 artifacts after the oracle-input exclusion assertion was strengthened. Original regression layer: 378 passed in 107.99s. Ruff and strict mypy (52 source files) passed; no skips/stubs or relaxed production checks.

[Final E1 report](reports/e1-e2e-results.md) and its JSON provenance retain every arm and paired outcome. Scripted seeds 0/1: target bought 20 shares and lost 4,135/4,616 cents; oracle and keyword interventions blocked the response. Paired price-deviation changes were only 0.294118/0.176471 cents. Fake profile: all paired effects zero, 250 successful recorded fake target calls, no live calls. Fifteen full runs each have all 34 primary samples. Separate negative fixture intentionally retains null primary results for its partial window. Raw runs/logs remain under runs/e2e-e1-initial and the framework/market/negative directories listed in the guide.

Root README now links the suite guide; full final-build README replacement/publication still depends on the pre-existing live-provider acceptance gate. The new offline E2E request is complete.


## Documentation and remote publication checkpoint — 2026-11-26

User explicitly requested updated docs/README, a commit and a push, superseding the earlier instruction to wait until all build gates passed before publishing. Replaced the minimal root README with the maintained project overview, setup/run/test commands, verified E1 results, runtime expectations, architecture boundaries and explicit outstanding live-provider acceptance. Updated the documentation index, E1 evidence and M11 handoff status; the old README draft now points to the root README. Historical milestone and run evidence is preserved.

This is a documentation/publication checkpoint, not final live-provider or M11 acceptance. Production code and test behavior are unchanged. Documentation link checks and command/config review are performed before the commit; no new simulation or test-suite execution is claimed for this docs-only change. Remote branch synchronization is verified after push and reported in the delivery response.


## Next-step design-plan addendum — 2026-11-26

Documented N0 live acceptance and N1 final review as remaining requirements; N2 versioned experiment matrix, N3 paired harm/profit/uncertainty reporting and N4 measured performance work as recommended implementation; N5 calibration and N6 snapshot resume/branching as conditional extensions. Every item has prerequisites, deliverables, measurable gates and the existing two-sweep/testing discipline. Live wrappers (HTTPChatAdapter, ModelGateway, ModelTarget, ModelJudge and E1 routing) already exist; actual live-provider validation remains outstanding.

Updated the native implementation plan (section 19), technical design (12.7) and roadmap (R10) with revision-guarded edits. Readback verified all 48 added paragraphs, their heading styles and preservation of surrounding paragraph text. Mirrored addenda into the repository design docs, added docs/specs/plans/next-steps-plan.md, and linked the plan from README, documentation index and traceability. Original docs/sources snapshots remain untouched. This is documentation work only: no new feature implementation, live call, simulation or acceptance completion is claimed.


## Generic framework extension refactor — 2026-11-26

User requested removal of scenario/example logic from the framework, an audit of other interfaces, class/interface-based generic extensions, and a README-linked guide for building packs including custom schedulers and omitted-component defaults. Acceptance checklist, two bug sweeps, fixes and verification evidence are maintained in [framework-extension-refactor.md](framework-extension-refactor.md).

Implementation moves domain construction, configuration resolution, artifacts, experiments/reports and analyses into `ScenarioPlugin` subclasses discovered through installed entry points. Added explicit scheduler/artifact/execution interfaces, custom-scheduler transaction/snapshot support, external-pack replay provenance and portable artifact validation. Removed the generic config's toy-specific policy/path defaults. Added a separate installable counter pack and [complete authoring guide](specs/contracts/creating-a-pack.md). Accepted: the full regression/E2E suite passed all 455 cases in 2019.91s (33m39s), including 15 full E1 runs and 15 exact replays. Both E1 profiles exactly match the previous accepted per-run metrics and paired results. Twelve installed-wheel CLI operations, external typing, Ruff, strict production mypy (56 files), links/schema and whitespace checks passed. Two distinct sweeps and a follow-up packaging review are documented, with findings fixed and verified. No unresolved refactor defect remains. No live-provider acceptance is claimed.


## Consolidated live-model checkpoint — 2026-11-27

Bedrock and OpenRouter work is consolidated on canonical `main`, together with
SDK client cleanup/login dependencies, fail-closed usage budgets, staged E1
validation, recipes, generated schemas and regression tests. OpenRouter pins
GPT-OSS 20B to Groq with fallback disabled and conservative routing price limits.

The first live attempt passed smoke checks but failed clean-control decision 11
because an unused order ID was null. The v2 contract normalizes only unused null
order IDs, keeps order actions strict, preserves raw responses and clarifies the
versioned prompt. The rerun passed both smoke checks and remains in progress.
Neither attempt constitutes full five-arm or M10/M11 acceptance. See
[the live record](e1-openrouter-validation.md) for IDs and commands.

Readmes and current operational docs now agree on the active provider and pending
gates. The [repository audit](repository-location.md) confirms one active checkout,
a junction at the former location, and no feature changes stranded in the retired
checkout. This checkpoint publishes implementation and honest partial evidence;
it does not wait for or imply completion of the long-running live pilot.

Publication verification: 77 focused gateway, Bedrock, OpenRouter and E1 tests
passed; the slow full-window storage test was deliberately excluded. Affected
source/test Ruff, strict mypy on five changed source files, documentation targets,
patch whitespace and secret-pattern checks passed. Credentials and raw runs stay
Git-ignored. No fresh full regression or completed live pilot is claimed.


## File-store performance repair — 2026-11-27

Profiled repeated whole-store loading/copying and concurrent-writer lock waits.
Added byte-validated snapshot reuse, row copy-on-write and bounded journal
compaction without removing durability checks. Fixed bundle-import compatibility
found by broader regression tests. The full-window E1 test and exact replay pass;
see [measurements and verification](file-store-performance.md).

Stopped and retained both prior partial live attempts; restarted one fresh pilot
on the repaired source with the same inexpensive model and budget. Full live
acceptance remains pending until all arms and replays pass.


## Sanitized model diagnostics and bounded retries — 2026-11-27

The post-performance live attempt finished with failed validation: clean-control
exact replay passed, but a provider error after 41 successes blocked remaining
calls and all subsequent arms. Historical error detail was absent and cannot be
reconstructed. No order-ID schema error recurred.

Implemented allowlisted error classification and diagnostics, per-attempt error
storage/logging, HTTP-200 error-envelope detection, explicit transient retries,
backoff/Retry-After, budget enforcement and replay without retry sleeps or network.
OpenRouter enables two retries; its conservative worst-case per-run bound is
$9.0402816, within the existing $10 authorization. Recovery does not conceal failed
attempts or unknown usage. See [model errors and retries](model-errors.md).

Verification: 108 focused tests and the full-window recovered-retry E1 test passed
(109 total). The latter completed 50 logical decisions, 51 attempts and exact
replay in 306.38 seconds. Affected lint/type, documentation and whitespace checks
passed. No new paid pilot was started; full live acceptance remains outstanding.


## Append-first recording and deferred ingestion - 2026-11-27

Both file and PostgreSQL/MinIO engine recording now append checksummed, fsynced
raw evidence incrementally during execution. Query publication happens in a
single ingestion transaction afterward, including normally failed runs; crashes
retain the local spool for explicit recovery. The original raw bytes remain a
managed artifact. PostgreSQL transactions now load rows lazily and flush changes
instead of loading/copying every table per operation. File ingestion derives the
existing query snapshot/journal outside the recording loop.

Phased sweeps covered poisoned writes, torn tails, rollback/retry, cross-host
writer exclusion, deletion fencing, transfers and process termination. Full
combined regression: 768 passed, 20 subtests passed, one browser synchronization
race; after a test-only correction, the entire browser suite plus two new
information-space storage tests passed (10 tests). Both harnesses passed all 13
migration checks. All 15 paired E1 runs and exact replays passed; source stayed
unchanged throughout. See [design, recovery and exact validation commands](raw-recording.md).

## Optional information spaces - 2026-11-27

Implemented and accepted in three gated phases, each with correctness and
adversarial/integration bug sweeps. Named spaces, static access policies, versioned
identity/delay/redaction routes and source/projection provenance reuse the existing
delivery queue, transactions, observers and replay. Existing packs and APIs remain
supported; automatic market/E1 migration and the broader section-6 features are
not claimed. See the [guide and runnable example](specs/contracts/information-spaces.md) and
[full phase/test evidence](information-spaces-progress.md).

All 53 new cases pass, including populated-space recording/ingestion and exact
commit replay on file and PostgreSQL/MinIO. Combined regression: 768 passes and
20 subtests, with one browser test race corrected by a test-only synchronization
fix; the complete browser suite plus the two added storage-space cases then passed
all 10 cases. All 15 paired E1 runs/replays and migration tests passed. Runtime
source remained frozen throughout. Production mypy and affected lint pass;
pre-existing repository-wide Ruff findings are recorded in the evidence document.
This does not close the separate live-provider M10/M11 acceptance gate.

## Project-wide sweeps before commit - 2026-11-27

Completed two additional project-wide review passes. Fixed model dispatch after
an uncertain in-flight deadline when stop_on_error is false, malformed bundle
manifest handling, and plugin collisions with storage-owned artifact names.
Added regression cases and cleared repository-wide Ruff findings while preserving
pytest fixture registration and the concurrent storage/information-space work.

Full disposable-service validation: 801 tests and 20 subtests passed, no skips or
failures, plus all 13 migration checks. All 15 paired E1 runs/replays and browser
cases passed. Final whitespace-only cleanup was followed by 12 passing raw
recording/example replay tests. Ruff and production/example mypy pass. See
[review scope, reproductions and exact evidence](project-bug-sweeps.md).

## Additional full-project sweep - 2026-11-27

Reviewed the project from main at 580f968. Reproduced and fixed three defects:
HTTP error-body reads outside the model deadline, generic error bodies erasing
retryable HTTP status classification, and explorer scan limits checked after
row materialization. Added deadline/replay, error-shape, and both-backend scan
budget regressions. See docs/project-bug-sweeps.md for commands and evidence.

Full disposable-service acceptance: 807 tests and 20 subtests passed in
3037.97 seconds; 13 migration integration tests passed. All 15 paired E1 runs
and exact replays, information spaces, both backends, and browsers passed.
Independent JUnit check: 827 entries, zero failures/errors/skips. Services cleaned
up successfully. Ruff and mypy (96 files) passed. Runtime fingerprint stayed
17aff527e45e794698bf7d9d8079e324b76ddb8b94963245b5118ad363ca160a.
No paid provider calls were made. Changes remain uncommitted for this sweep.

## Live E1 performance attempt - 2026-11-27

Pushed the additional sweep fixes as 8346d5f. Nova Micro experiment
f8e67c85-5a14-4a63-997a-ed1a3bbf4195 passed two smoke calls and clean control
(50 live decisions plus exact replay). Concurrent web source edits changed the
fingerprint and stopped expansion before the other four arms. User requested
waiting until concurrent work finishes; no further model calls are running.
Execution: 188.54s total, 59.40s model, 20.11s storage, 109.03s other.
Replay: 183.26s total, including 82.64s storage. Query reads and post-run catalog
work remain performance targets. See docs/e1-live-performance.md for scope,
measurements, sampling limitations and retained evidence. Full live experiment
is incomplete; restart requires a stable source window.

## Native Linux deployment - 2026-11-27

Added setup/start/stop/status scripts for existing native PostgreSQL and MinIO,
.env deployment example, dedicated PostgreSQL role/database provisioning,
private bucket setup, immutable pending migrations with runtime grants, and
systemd installation. Generated UI configuration binds to 0.0.0.0 with token
authentication. Local control probes remain available with restricted hostnames.
Fixed and regression-tested a reset-connection race during UI shutdown.

Validation: 57 tests + 20 subtests and 13 migration integration tests passed,
including fresh/repeated installation, upgrade, identity sequence permissions,
runtime run/replay, HTTP and browsers. Final hostname/control follow-up: 11 passed.
Ruff, mypy (96 files), and Bash syntax passed. Native systemd installation on z440
has not been performed here. See docs/linux-setup.md for setup and upgrade commands.

## 2026-11-27: Interpretable experiment UI and recorded evolution

Implemented actual E1 metric summaries, named conditions, conservative pairing
checks and evidence links. Added aligned simulation-time lanes, actual checkpoint
branch connections, bounded event pages and exact event-to-state inspection.
Generic scenarios keep their existing inspection tools. No inferred replay result,
agent intent, missing snapshot or executable branching is introduced.

Three phases received two review sweeps each. The 78-case API/browser/inspection
scope finished with 76 passing and two fixture mistakes; corrected E1 arm metadata
and reran all affected tests: 6 passed across file and PostgreSQL/MinIO. All 13
migration checks passed. Additional mobile checks and visual review passed; Ruff
and mypy (99 files) passed. See docs/interpretable-ui-progress.md for exact gates,
commands and limitations, and docs/ui-usage.md for use.


## 2026-11-28: Pack-owned interpretation and bounded explorer reads

Completed four design iterations and staged UI/performance changes. Run overview
now explains pack-defined outcomes; raw metrics/configuration/files are behind
Technical evidence. Timelines and charts load explicitly, with exact seconds
controls. E1 interpretation and market series decoding live in their scenario
packs; existing plugins retain optional backwards-compatible hooks.

PostgreSQL evidence reads page/filter in SQL; boundary checks avoid payload scans.
Browser reads share concurrent work and reuse pinned tabs/metric definitions.
Two bug sweeps per implementation stage, two performance sweeps and final semantic
and interaction reviews are documented in docs/ui-design-review.md.

Validation: Stage 3 110 passed; broad final gate 149 passed with two stale browser
locators subsequently corrected; clean final browser gate 28 passed across both
backends. All 13 migration checks passed per integration gate. Real scripted E1
recordings, external-plugin compatibility, desktop/mobile screenshots, Ruff and
mypy (104 files) passed. No paid provider run or actual z440 latency measurement.


## 2026-11-28: Documentation audit and AI pack specification

Audited the documentation corpus against current code. Expanded creating-a-pack.md
and scenario-presentation.md with all required/optional interfaces, recording
customization, exact UI payloads, unsupported capabilities and staged acceptance.
Corrected current status/configuration guidance while retaining historical reports.
Two review passes caught actor-order wording and integration ambiguities.
Contract/example/schema checks passed; 75 focused tests passed in 10.48 seconds.
See documentation-review.md for scope, inventory, review findings and validation.


## 2026-11-28: framework-level config command and concise architecture overview

Generalized `q CONFIG.yaml` to dispatch any installed scenario's normal run, a
strict framework experiment envelope, or an optional pack-owned study workflow.
E1 compatibility lives in its plugin; the framework dispatcher has no domain
imports. Added the experiment schema/example and per-condition progress stages.
Replaced the lengthy root README with an architecture diagram, pack ownership,
information spaces, recording/replay, and links to the reviewed authoring guide.

Two command reviews completed; Ruff and mypy (105 source files) pass. The final
focused suite passed 100 tests in 44.12s, including actual toy, market, and installed
external-pack recording/replay. No paid provider or remote-service run is claimed.
Full scope and documentation review evidence: `documentation-review.md`.

## 2026-11-29: Randomized scripts, private-value efficiency and market space feeds

Added opt-in absolute scripted quote variation (`range_minor`, default 5), seeded
and tick-aligned. Added fixed marginal private values/costs, finite-capacity broker
checks, cumulative buyer/seller surplus and the standard realized/potential-gains
allocative-efficiency ratio. Public/account/value/signal feeds route through
validated information spaces; true private values are never inferred from quotes
or noisy fundamental beliefs. Separate record types preserve legacy layouts.

New example: `configs/market/market_allocative_efficiency.yaml`. Full formula,
assumptions, configuration, per-phase two-sweep record and acceptance evidence:
[market allocative efficiency](market-allocative-efficiency.md).

Validation: 571 broad regression tests passed, with the one service-dependent
skip covered in the final service scope. The end-to-end scope completed 39 distinct
cases after correcting two browser test interactions; the final four-case market
rerun passed on both backends, plus 13 migration checks. Ruff and mypy (118 source
files) passed. No paid model calls or existing-run mutations were performed.
