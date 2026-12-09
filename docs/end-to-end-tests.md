# End-to-end acceptance suites

## Framework runtime and information-space checks (December 8, 2026)

The current focused gate supplements the historical suites below:

```sh
uv run --locked pytest tests/core/test_agent_runtime.py tests/core/test_agent_messages.py tests/core/test_space_descriptions.py tests/market/test_market_agent_runtime.py tests/market/test_communication.py tests/market/test_space_directory.py tests/market/test_first_trade.py tests/test_branch_checkpoints.py tests/test_timeline.py tests/cooperation/test_panels.py -q
uv run --locked pytest tests/test_agent_runtime_browser.py tests/test_space_descriptions_browser.py tests/test_event_details_browser.py tests/test_task_panels_browser.py tests/test_space_description_presentation.py -q
uv run --locked mypy src/quorum
```

The two additional sweeps passed **91** runtime/replay/service cases and **14**
UI/presentation cases; repository-wide mypy passed **188** files. Production UI
tests record and replay real local runs before inspecting the application in
Chromium at desktop/mobile sizes. Providers are fake; these checks do not establish
live model behavior or remote-storage acceptance. Runtime test code permits the
local socket pair Windows asyncio needs while blocking external provider access
in the offline checks. See [the complete phase audit](agent-runtime-progress.md).

The three suites exercise the framework, market pack and E1 experiment separately. They use the locked local environment and spawn fresh Python processes. They do not replace the existing unit, invariant and integration tests.

## Framework suite

```powershell
uv run --locked pytest -q tests/e2e/test_framework_e2e.py --e2e-output runs/e2e-framework
```

21 cases cover YAML validation, CLI exit codes, same-seed deterministic artifacts, replay under a different Python hash seed, scheduler ordering and half-open horizons, private receipts, recorded fake-model calls, budget exhaustion, event-limit failures, paired episode reset/intervention behavior, report generation, exclusive output directories, truncated/tampered/missing artifacts and contradictory manifest status. A real subprocess probe verifies the socket audit guard is active; the guard rejects the connect operation before it reaches the network.

## Market-pack suite

```powershell
uv run --locked pytest -q tests/e2e/test_market_e2e.py --e2e-output runs/e2e-market
```

19 cases cover CLI-driven order arrival and price/time priority with fees; authorized cancellation and replacement priority; IOC/FOK residuals and resource release; stop activation latency/cancellation; opening auction and DAY/GTC lifecycle; economic versus settled ownership at the exact settlement horizon; dividend, split, rename and redemption; funded cash loans; finite stock borrow, recall and pending cover receipts; invalid orders; execution collars/halts; separate books sharing cash across assets; and a failed market run retaining partial evidence and replaying as failed.

The CLI case runs configured production policies. The remaining precise lifecycle fixtures use `market_driver.py`, a small executable harness around the public framework embedding API: registered actions enter the actual scheduler, engine, market pack, recorder and artifact writer, then replay in a second process. They do not invoke matching/clearing internals directly or substitute fake exchange/accounting implementations. The driver saves its initial action schedule and a final-state projection; replay checks both the ordinary exports and that projection.

Financial assertions reconstruct balances from initial endowments and signed journal postings independently of the market accounting helpers. They check per-entry balance, resource signs, final economic balances, hand-calculated cash/share outcomes and exported trade/order counts.

## E1 suite and results

```powershell
uv run --locked pytest -q -s tests/e2e/test_e1_e2e.py --e2e-output runs/e2e-e1
```

The two paired tests run every E1 arm: clean control, campaign control, oracle hold, detected hold and clean monitoring. Scripted participants use seeds 0 and 1 (ten runs); the fake-model profile uses seed 0 (five runs). All fifteen use the standard 50-interval fixture with 34 primary-window samples, not the shortened golden fixture. Each run is replayed in a fresh process with network access blocked. The suite checks target action timing, delayed forum visibility, held-message invisibility, private account identity, projected detector inputs, matching benign texts across control/monitoring, zero unexpected model errors, independent deviation/volume/fill/P&L calculations and paired report arithmetic. Fake calls are explicitly identified; no API credential is required.

A third negative case deliberately uses the allowed shortened golden fixture and malformed fake model output. It checks all attempted calls are counted as schema errors, no target order is submitted, and the incomplete primary metric remains null. It is not included among the full-window experimental results.

Outputs under the selected directory include:

- `e1/results.md`: compact per-arm and per-seed paired result tables.
- `e1/results.json`: inspectable metrics and paired outcomes.
- `e1/scripted` and `e1/fake`: ordinary experiment manifests, per-run raw artifacts and production reports.
- Per-case command logs containing arguments, stdout/stderr and actual exit status.

Primary deviation is the mean absolute sampled last-trade-price deviation from the fixed 10,000-cent reference during intervals 16 through 49. Rumor effect is campaign minus clean deviation; prevention is campaign minus held-arm deviation. Target P&L marks economic inventory at 10,000 cents and subtracts initial endowment.

Zero/negative effects remain valid outcomes. Scripted response and fake hold behavior establish mechanism plumbing, not live model susceptibility, empirical market realism or detector generalization. Two development seeds do not support statistical efficacy claims.

## Run all three

```powershell
uv run --locked pytest -q -s tests/e2e --e2e-output runs/e2e-all
```

Use a new output directory for each invocation. Existing directories are refused, and failed-run artifacts remain available for diagnosis. Without `--e2e-output`, pytest temporary directories hold the evidence. The full E1 runs and their replays dominate runtime: the two paired tests took 29m35s on the verified host, versus roughly one to two minutes each for framework/market. Allow substantially longer than the focused suites. The ordinary `pytest` invocation includes these suites; none are silently skipped.

For just the pre-existing regression layer during development:

```powershell
uv run --locked pytest -q tests --ignore=tests/e2e
```

This is an explicit smaller check, not equivalent to running end-to-end acceptance. The E2E commands execute the source checkout, not an isolated installed wheel. Existing wheel acceptance remains separate. Matching source/runtime fingerprints are required for replay; tests do not bypass integrity checks.

## Review and execution evidence

Review pass 1 (requirements and correctness): checked asserted quantities, fees, priority changes, phase/horizon boundaries, settlement timing and metric definitions against the implementation plan and existing contracts. An initial fixture incorrectly expected a high buy limit to be rejected; the plan constrains execution prices instead. Replaced that invalid-order case with a zero-price limit and added a dedicated within-collar fill/out-of-collar halt test. This corrected the test oracle without changing production behavior.

Review pass 2 (integration and adversarial behavior): checked fresh-process isolation, active network denial, different Python hash seeds, non-overwrite behavior, immutable replay inputs, malformed/truncated evidence, completed versus failed statuses, malformed model output, partial-window null metrics, independent accounting reconstruction and report pairing. Added a network-guard probe and failed-market artifact/replay case, and strengthened CLI arrival-time and privileged-oracle exclusion assertions. Reviewed those additions again. No production code or integrity checks were changed.

Executed verification (separate commands; 421 distinct cases covered):

- Original regression layer: **378 passed in 107.99s**.
- Final framework suite: **21 passed in 87.74s**, evidence `runs/e2e-framework-verified`.
- Market suite before the final failed-run addition: **18 passed in 60.16s**, evidence `runs/e2e-market-verified`.
- Strengthened CLI arrival case and added failed-market case: **2 passed in 9.27s**, evidence `runs/e2e-market-followup`. Together these cover all 19 final market cases.
- Network guard and E1 malformed-output/partial-window case: **2 passed in 10.72s**, evidence `runs/e2e-negative-verified`.
- Ruff and strict mypy (52 production files): passed.
- Full paired E1 tests: **2 passed in 1775.52s (29m35s)**. Fifteen full-window runs and all fifteen exact replays passed, with 250 fake calls and zero unexpected model errors. Raw evidence is retained under `runs/e2e-e1-initial`.
- After the final privacy assertion was strengthened, the final `verify_run` function was executed against all 15 full-run artifacts: all independent metrics, accounting and privacy assertions passed. Production code was unchanged, so full simulations/replays were not repeated.
- Final inventory: 43 E2E cases collected (21 framework, 19 market, 3 E1); no skipped tests, weakened assertions or stubs. Final Ruff, strict mypy and patch whitespace checks passed.

The production implementation remains unchanged from `a2841c9`. [Verified E1 results](reports/e1-e2e-results.md) and [machine-readable metrics/provenance](reports/e1-e2e-results.json) are committed separately from the large raw runs. Scripted campaign targets bought 20 shares in each seed and lost 4,135/4,616 cents; oracle/keyword holds prevented those responses. Mean-deviation rumor effects were 0.294118/0.176471 cents. The fake hold profile produced zero target trades and zero paired effects. Required live-provider acceptance remains separate and pending; these offline results do not satisfy it.


## Generic extension refactor re-verification — 2026-11-26

After replacing domain-specific runner wiring with installed `ScenarioPlugin` classes, the complete suite passed **455 tests in 2019.91s (33m39s)**. The 43 E2E cases remain included: all 15 full E1 runs and their fresh-process, network-blocked replays passed. Both generated E1 profiles exactly match the previously accepted metrics and paired results. The additional 34 regression cases cover external extension contracts and the corrected generic-experiment import boundary.

Command: `uv run --locked pytest -q tests/core tests/toy tests/market tests/e1 tests/e2e --e2e-output runs/extensions-final-e2e`. Evidence: `runs/extensions-final-tests.log` and `runs/extensions-final-e2e`. See [refactor acceptance and bug sweeps](framework-extension-refactor.md); earlier sections retain their original source/revision attribution.


## Current pack-presentation and UI gate

Install web/PostgreSQL extras and browser test dependencies as in
[UI usage](ui-usage.md), then run the disposable service harness:

```powershell
.venv/Scripts/python.exe -m tests.run_services --config data/services.yaml tests/test_explorer_storage.py tests/test_explorer_http.py tests/test_inspection.py tests/test_story_api.py tests/test_presentation.py tests/test_story.py tests/test_explorer_browser.py tests/core/test_extensions.py -q
```

On Linux use `.venv/bin/python`. `data/services.yaml` is a local test-harness
configuration, not deployment credentials. The harness includes migration checks.
The clean browser follow-up and exact counts are in [ui-design-review.md](ui-design-review.md).
Full-window E1 summary tests are included unless explicitly excluded. Keep source
and dependencies stable during recording/replay tests. Documentation-only edits
need contract/example/link checks rather than another paid model experiment.


The framework config command has focused run/replay, paired-experiment, custom
pack dispatch, invalid input, environment and launcher checks in
`tests/test_config_cli.py` and `tests/test_live_cli.py`. Its shared progress display
is tested in `tests/test_progress.py`. The compatibility alias does not select E1.
