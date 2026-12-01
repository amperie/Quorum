# Fresh review follow-up

Implemented November 30, 2026, without CI changes.

## Phases and sweeps

1. **Histogram and static checks.** First sweep reconciled inclusive integer bin
   boundaries with assignment. Second covered uneven spans, single-tick windows,
   and timestamps above JavaScript's integer precision range. Overview tests:
   12 passed. Fixed the reset-script test import order and used an explicit
   Windows platform branch for subprocess creation flags.
2. **Pack-owned UI.** First sweep removed scenario-name, metric-key, and market
   configuration assumptions from generic badge and outcome formatting code.
   Second covered missing, duplicate, stale, incomplete, and differently scoped
   metrics, plus external presentation defaults. It caught and fixed an outcome
   helper's assumption that a run always included a scenario field. Packs can
   declare `headline_metric` referencing a metric description and provide
   `outcome_display(config, units)` with explicit display scaling. Discovery
   requests declared headline metrics; the client no longer chooses market keys.
3. **Engine.** First sweep replaced tuple concatenation on each event append with
   an internal list while retaining the public tuple interface. Information-space
   snapshots are constructed and validated once instead of first constructing
   a base snapshot. Second checked atomic sink failures, copy isolation, strict
   record validation, replay, and cancelled replay behavior. Cancellation no
   longer requires consumption of future model responses.
4. **Replay and comparison.** First sweep added a scoped `replay_hash` while
   retaining broad `code_hash` provenance. Second checked legacy manifests,
   changed execution code, UI-only changes, malformed hashes, and external pack
   provenance. Scope includes core, bootstrap, runner, recording/execution and
   branching services; bundled packs declare their own roots (E1 includes market).
   Runtime/dependency and per-commit checks remain. Legacy manifests keep strict
   broad-hash matching; there is no automatic migration or bypass.
   New metric definitions and round series use recorded comparison identity
   combining execution and pack provenance. Chart groups also retain metric
   definitions, scope, parameters, scientific configuration, model configuration,
   horizon, and runtime identity; metric version alone is not sufficient.
5. **Research presentation.** First sweep made target P&L and signed fills visible
   beside E1 price deviation. Second checked missingness, units, distinct time
   windows, fixed-price marking, and a golden scripted outcome. These are
   companion outcomes, not a retrospective change to the original primary
   endpoint. The UI explicitly states the fixed-rumor detector limitation.
   Corrected negotiation documentation to ten seeds and the current parallel setup.

## Final cross-change gate

- Focused engine/contracts/recording/agents/spaces/external-pack/replay/story/chart
  gate: 144 passed, 11 remote-service skips, one stale asset assertion failed.
  The assertion referenced a removed pre-bundle JavaScript file; changed it to
  the current production bundle. Its rerun plus review regressions and a short
  E1 golden scenario: 6 passed.
- Browser badge/tooltips and reset-script checks: 13 passed.
- Frontend type/lint checks, all 6 unit tests, and production build passed.
- Ruff passed repository-wide. Linux and Windows mypy each passed all 134 files.
- A broader core/E1 run was interrupted after it reached slow simulation tests;
  it is not claimed as a passing gate. Its obsolete broad-hash tamper assertion
  was updated to tamper the new replay identity and passed in the focused gate.
  The external review's two unnamed failures cannot be matched reliably to
  specific tests from the supplied report. The stale asset failure above was
  independently reproduced and corrected.

No paid models, full 100-round benchmark, remote database suite, or CI workflow
was run or added in this follow-up. Existing user recordings were not modified.

## Remaining limits

Full-state hashing and validation still traverse growing state. The engine
changes remove redundant work; they do not make total runtime linear. Permanent
record-encoding caches and blindly trusting previously constructed records were
not introduced because they could hide mutation and produce stale hashes.

Scoped replay identity deliberately remains conservative for execution code and
pack changes. Ray's live worker provenance checks remain strict. Chart groups
are compatibility partitions, not evidence of causal comparability.

Held-out rumor experiments, changing the preregistered primary endpoint, and a
cross-worker provider rate limiter remain separate research/execution changes.
The existing parallel example still budgets each worker's provider rate explicitly.
