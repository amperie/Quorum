# Three codebase bug sweeps — 2026-11-26

> Historical implementation/review evidence: results and limitations below belong
> to their stated revision and phase. For current behavior and later fixes, use
> [the documentation index](README.md), [UI review](ui-design-review.md), and
> [raw-recording acceptance](raw-recording.md). Retained test counts are not a new
> validation claim for the current checkout.

Baseline: local commit `11236d6`. Scope: all 52 Python source files (about 6,000 lines), the pilot script, configuration/entry-point wiring, and the 24 test modules. These were three manual passes by the same reviewer, not three independent reviewers. Source inspection, targeted failing regressions, fault injection, and full-suite execution were used together. No live provider call was made.

## Sweep 1 — correctness and state integrity

Reviewed records/codecs/registration, scheduler ordering and horizons, transactional ownership, account and journal conservation, matching/priority, auctions/sessions, settlement, corporate actions, margin/lending, agent sizing, and E1 scoring.

| Finding | Impact | Fix and reproduction |
|---|---|---|
| S1-1: scenario validation/transition received the queued command by reference | A callback using object.__setattr__ could change the queue even when its transaction failed | Pass copied commands to both scenario hooks. Two regressions reproduced changed canonical snapshots before the fix. |
| S1-2: metrics callback received committed event objects by reference | Metrics calculation could silently rewrite the audit trail | Pass a copied event history. Regression reproduced mutation of both events and commit payloads. |
| S1-3: recovered accounts remained in liquidation_accounts | A second maintenance breach could restrict the account without scheduling liquidation | Remove a flat, debt-free recovered account from the liquidation set. Regression recovers an account, opens a financed position, then triggers another breach. |
| S1-4: maker sizing subtracted collateral twice | Available cash was understated and valid cover bids disappeared | reserved_cash already includes collateral; subtract it only once. Real short-position fixture now produces the expected 10-share bid. |

All five new sweep-1 cases failed before their fixes. Engine plus margin suite then passed 44 tests.

## Sweep 2 — integration and partial failures

Revisited the framework/scenario interface and action arrival paths, stop activation versus broker checks, loan/resource release, cancel/re-entry timing, public/private feed delivery, paired reset and report completeness, CLI behavior, and the process pilot's status accounting.

| Finding | Impact | Fix and reproduction |
|---|---|---|
| S2-1: stop-market activation repriced protection but omitted initial-margin/account-status checks | An activated order could execute although the equivalent fresh order failed current risk requirements | Reserve on a candidate, check active status and initial margin, and publish the candidate only on success. Failure expires/releases the original stop. Regression reproduced 18 purchased shares where only the original 8 should remain. |
| S2-2: sensitivity batch aborted on a single run/artifact exception | Later variants never ran and the aggregate report disappeared | Persist pending/running/final rows, capture individual failures, continue independent variants, and produce a failed aggregate report with null missing diagnostics. Injected artifact failure reproduced the abort; the fixed test retains all six variants. |

Integration evidence: margin, sessions and market replay suites passed 77 tests. A separate 12-case probe varied private/public feedback delays (1, 9, 11, 25) and parent arrival latency (1, 11, 25); every run completed and filled at most its three-share parent cap. Some filled two shares; incomplete execution was retained rather than treated as a correctness failure.

## Sweep 3 — adversarial inputs, replay and credential boundaries

Revisited typed/schema rejection, actor authentication, private projections and oracle separation, mutation boundaries, deterministic RNG scopes, model budgets/fallbacks, recorder finalization, corrupt/unused records, installed fingerprints, output-path checks, and failed experimental outcomes.

| Finding | Impact | Fix and reproduction |
|---|---|---|
| S3-1: final model metadata came only from committed engine snapshots | A real response recorded just before a transaction failed made the failed run unreplayable | Derive model/prompt versions from the gateway's recorded attempts. A failure immediately after a response now replays without a provider. |
| S3-2: failed replays skipped the unused-response check | Extra, correctly chained responses could survive replay validation | Check complete consumption after failed as well as successful engine runs. Regression adds an unused response and updates chain metadata; it is rejected explicitly. |
| S3-3: HTTP adapter followed redirects | A credential-bearing request could leave its explicitly configured endpoint | Reject redirects through an explicit urllib handler. An entirely mocked HTTPS redirect reproduced the old behavior; a separate synthetic transport confirmed that the Authorization header crossed hosts. The fixed adapter stops at the configured endpoint. No actual network or real credential was used. |
| S3-4: E1 metrics counted only committed model calls | A failed transaction could report no model execution and hide the attempted call/error | Count gateway attempts, including those preceding transaction failure. Regression reproduced model_execution=none after an actual fake schema-error response. |

The failed-run metadata defect was fixed first; the extra-response regression then reproduced acceptance of the forged extra record independently, before adding the consumption check. Redirect and E1 metric regressions also failed before fixes.

## Follow-up review and verification

Reviewed every patch again: copied hook arguments preserve original command IDs; margin recovery permits another liquidation cycle without retrying an unresolved cycle; stop risk failure discards candidate funding; sensitivity exceptions do not suppress later variants; failed-run metadata/counts reflect all recorded attempts; replay remains provider-free; redirect rejection flows through the existing sanitized provider-error fallback.

- Full suite after the first nine fixes: **368 passed in 95.63s**.
- Final full suite including the E1 failed-transaction metric regression: **369 passed in 97.64s**.
- Ruff: passed. Strict mypy: passed on all 52 source files.
- Wheel/source build, isolated wheel installation, and toy run/replay passed at runs/three-sweeps-wheel (hash f86d04d2650e489197e6283888e706752ff6144077c5e3f52445bf767382ff86).
- New full-market run and exact replay **passed**, including all 1,400 commits and derived artifacts, at `runs/three-sweeps-market`. Hash: `aaf125c81793b5dd8c31e6a6f02d0379eb25b3de869aadeb6b026156bc4a0bff`. Diagnostics are saved in reports/three-sweeps-market-diagnostics.{md,json}.
- No skipped tests, weakened assertions, or stubs were introduced.
- Earlier pilot/full-market artifacts remain evidence for commit `11236d6`; their source fingerprints intentionally differ after these fixes. No historical acceptance result has been rewritten as a new-source result.
- Required live-provider M10 acceptance remains pending its previously requested configuration/credential/budget. That dependency does not block these offline bug sweeps.

## Coverage map

Each pass followed these components through its respective correctness, integration, or adversarial lens; not every component produced a finding.

| Area | Files |
|---|---|
| Core contracts and execution | contracts, codec, registry, config, scheduler, engine, agents, delivery, randomness |
| Models and evidence | models, observers, experiments, recording, replay |
| Market finance/execution | types, config, accounting, broker, book, advanced, auction, sessions, controls, clearing, corporate, margin, risk |
| Market integration/reporting | scenario, data, agents, diagnostics, artifacts |
| E1 | config, scenario, agents, models, factory, metrics, report |
| Composition and operations | runner, bootstrap, CLI, module/package initializers, toy scenario/agents, scripts/run_e1_pilot.py |

All ten identified defects are fixed and covered by eleven new regression cases. No finding from these sweeps remains unresolved.

These sweeps reduce known defects; they are not a proof that the implementation contains no further bugs.
