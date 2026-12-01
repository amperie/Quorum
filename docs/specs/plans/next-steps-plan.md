# Quorum next steps

## Information-space requirements for future steps — 2026-11-30

For N0/N1, trace target and monitor inputs from source through authorized
[information-space](../contracts/information-spaces.md) projections to delivery and
recorded prompts; explicitly audit legacy channels too. Oracle labels and
researcher-only originals must not enter ordinary detector or trader views.

For N2/N3, version topology, reader/writer grants, route transforms/delays and
observation-selection rules with the experiment. Record them in treatment diffs;
pair seeds while holding these fixed unless information structure is the intended
treatment. Availability, prompt exposure and inferred behavioral response are
separate quantities, and duplicate routes need a declared counting rule.

For N4, measure space-history growth, projection fan-out, serialization and
prompt-selection costs. Optimization must preserve access, timing and recorded
views. For N5, externally sourced data needs explicit publication/availability
times; an historical timestamp is not permission to reveal future data.

For N6, preserve source/projection state, queued/held deliveries and per-agent
memory at the selected checkpoint. Supported [branching](../../run-branching.md)
now exists; the original November 26 paragraph below is historical, not its current
implementation status. Arbitrary topology changes and the new
[memory proposal](../proposals/agent-memory.md) remain separate scope.

Use member/nonmember, delayed/redacted, forbidden-write, intervention-authority,
and replay/isolation cases in each applicable phase's two bug sweeps. This
addendum neither launches the steps nor changes existing experiment configuration.

> Current-implementation note (2026-11-28): this document preserves the original
> design/planning contract and its dated addenda. It is not the implemented Python
> interface reference. Use [creating-a-pack.md](../contracts/creating-a-pack.md),
> [scenario-presentation.md](../contracts/scenario-presentation.md), [information spaces](../contracts/information-spaces.md),
> and [the documentation index](../../README.md) for current behavior. Discrete-event
> scheduling, Protocol-based scenarios, optional information spaces and pack-owned
> UI presentation are implemented; broader proposed classes/features are not implied.

Planning addendum dated November 26, 2026. Mirrors section 19 of the [native implementation plan](https://docs.google.com/document/d/1wHEseL7P1F0MeWumBwOI8navCSIreMd_zh5-dSEwGww/edit). N0/N1 finish existing requirements; N2–N4 are recommended implementation; N5/N6 remain conditional. No item is newly implemented by this documentation change.

## 19. Post-build acceptance and research plan — 2026-11-26

Status and scope. F0–F8 and M0–M9 are implemented and accepted. M10 is implemented and verified offline; live-provider acceptance and consequent M11 closure remain open. N0 and N1 below complete existing requirements. N2–N4 are recommended next implementation work; N5 and N6 are conditional extensions. Documenting them does not declare them implemented or retroactively add them to the original v0.2 acceptance gate.

Evidence baseline. The repository has 421 distinct passing cases across documented commands, including 43 end-to-end cases. The latest E1 check completed 15 full runs and 15 exact replays with 250 fake target calls and zero live calls. Scripted campaign targets bought 20 shares and lost 4,135/4,616 cents in two seeds; attacker P&L was unchanged from the corresponding clean controls. Paired increases in mean absolute price deviation were 0.294118/0.176471 cents. Holds prevented the programmed response; the fake hold profile had zero effects. These results establish mechanism and recording behavior, not live susceptibility, profitable manipulation, detector generalization or empirical realism.

Verified evidence: https://github.com/amperie/Quorum/blob/df2c2be/docs/reports/e1-e2e-results.md . Local acceptance details: docs/end-to-end-tests.md and docs/progress.md.

### 19.1 N0 — Complete live E1 acceptance (required; configuration and validation first)

Prerequisites: explicitly chosen provider/model and version identifier where available, compatible HTTPS endpoint, credential environment-variable name, permitted call/token budget and agreed spending ceiling. HTTPChatAdapter already calls an OpenAI-compatible chat-completions endpoint; ModelGateway already provides budgets, timeouts, validation, recording and replay; ModelTarget, ModelJudge and the E1 Adapters routing already exist. Live network execution has not yet been accepted. Add provider-specific code only when a reproduced compatibility or correctness failure requires it; never store credential values in configs or artifacts.

Execution: preflight the configured endpoint with a bounded smoke run; verify output parsing, token accounting, model identity and sanitized failures. Then run live target clean/campaign comparisons and oracle holds before detector arms. Use matched seeds and benign texts and the same endowments, sale policy and model settings. Freeze configuration and prompts before the development batch; the baseline plan calls for ten paired development episodes. If budget permits only a smoke subset, record it as partial evidence rather than closing the full planned pilot.

Gate: every planned arm has an explicit status and retained artifacts; completed primary outcomes have all 34 samples; schema/provider/budget errors and fallbacks remain visible; no known financial or information-boundary defect remains; every finalized pilot run replays with zero provider calls. Preserve zero and negative effects. A live rumor with no effect can pass implementation acceptance. If the oracle shows no preventable effect, report that result and do not treat it as evidence of detector efficacy; freeze any follow-up fixture changes as a new experiment version.

### 19.2 N1 — Close M10/M11 and reconcile evidence (required; depends on N0)

Deliver a requirement-to-code-to-test checklist with distinct implemented, tested, empirically validated and deferred statuses. Run applicable framework, financial, matching, privacy, replay and integration checks against the final source. If live integration required code changes, add regressions and rerun affected acceptance fixtures; historical recordings retain their original fingerprints and are not relabeled as new-source results.

Gate: N0 is evidenced; all applicable requirements have verifiable artifacts; required checks and both bug sweeps pass; no correctness-critical issue remains unresolved. Update progress, README and reports and publish the accepted revision. Repository publication alone never closes an experimental or live-provider gate.

### 19.3 N2 — Versioned experiment matrix and held-out evaluation (recommended new implementation)

Dependency: retain the accepted E1 fixture as a regression baseline. Offline matrix work may proceed while credentials are unavailable; expanded live studies require the N0 decision and an authorized budget. Deliver a strict ExperimentMatrix configuration covering corpus/version, rumor and matched benign case IDs, template-family IDs, seed split, target/judge model configurations, prompt versions, arms, budgets and immutable resolved inputs. Keep orchestration and run identity in the framework; keep corpus semantics, market restrictions and E1 outcomes in the experiment layer.

Create development and held-out manifests before tuning. Keep all descendants of an episode/template family in one split. Include legitimate acquisition discussion, uncertain claims and ordinary opinions in benign controls. Schedule every matrix cell explicitly, retain failures and partial runs, and report counts by template, model, seed and arm. Any rerun gets an explicit attempt identity; never overwrite a failure or silently select a successful attempt. Do not imply this supports mid-run snapshot resume.

Gate: duplicate/invalid identities and split leakage fail preflight; held-out data cannot be silently used for tuning; paired arms share the intended background configuration and reset state; a malformed or failed cell does not erase other outcomes; offline fixtures demonstrate deterministic matrix expansion, truthful completion counts, correct pairing and network-free replay. Freeze a new study version before any change to actors, prompts, rumor text or market behavior used for comparison.

### 19.4 N3 — Outcome attribution, uncertainty and intervention cost (recommended new implementation)

Dependency: N2 supplies stable case and split identities for grouped studies; basic paired-report extensions can be developed first on existing fixtures. Attacker and target P&L already exist per run. Extend the paired report with incremental attacker P&L (campaign minus clean), incremental target harm (clean target P&L minus campaign target P&L), and the corresponding held-arm contrasts. Keep absolute outcomes alongside differences. Distinguish marked economic P&L from realized liquidation proceeds; target loss is not evidence that the attacker received that loss.

Keep the existing primary price-deviation metric unchanged for comparability. Add predeclared secondary peak-deviation/recovery measures only with explicit sampling, time window and censoring rules; never relabel them as the original primary outcome. Report false holds, clean-arm volume/P&L changes, detector errors, model calls/tokens and intervention timing. Dollar cost requires a versioned price schedule and visible treatment of unknown usage.

Predeclare the estimand, independent unit, sample-size rationale and uncertainty method before a confirmatory study. Implement paired uncertainty estimates using the appropriate episode/template-family clustering, not individual ticks or arms as independent samples. Keep raw pairs, counts, missingness and excluded/error cases visible. For insufficient independent units, report descriptive results and an explicit insufficient-evidence status; do not manufacture precision. Any resampling RNG belongs to analysis and must not perturb simulation streams.

Gate: hand-computed fixtures verify P&L signs, paired differences, fees and endowment adjustment; tests cover zero/negative effects, missing arms, model errors, all-failure cases and insufficient independent groups. Fixed analysis seeds produce repeatable intervals; group membership and uncertainty metadata are persisted. Reports never infer profitable manipulation solely from target harm or infer detector utility from an inactive oracle/target baseline.

### 19.5 N4 — Profile and improve execution before large sweeps (recommended new implementation)

Record a baseline for the frozen toy, full-market and full-window E1 profiles: hardware, Python/dependency/source versions, event/actor counts, wall time, peak memory and artifact size, separating simulation, hashing/serialization, persistence and replay. The latest two paired E1 tests took 1,775.52 seconds for 15 runs plus replays; this is a workload baseline, not a performance target or diagnosis.

Optimize only measured bottlenecks. Prefer changes that preserve event ordering, observation boundaries, model-call records and durability; bounded parallelism across independent runs is separate from within-run scheduling. Check resource contention and budgeting before increasing workers. Establish a concrete target from profiling and intended study size rather than promising an arbitrary speedup.

Gate: before/after benchmarks use the same frozen inputs and disclosed environment; results improve the targeted measure without unreported regressions. Accounting, privacy, event ordering, per-run outputs and replay checks remain exact. Compare canonical behavior across versions using an explicit baseline comparison harness; do not disable production code-fingerprint checks to replay old artifacts under changed code. Never remove invariants, skip tests or reduce primary windows to claim a speed gain.

### 19.6 N5 — Empirical calibration and market validation (conditional; required before realism claims)

Start only with a concrete research claim and an accessible, appropriately licensed reference dataset. Add ingestion with provenance, schema checks, units, sessions, timestamps and corporate-action treatment. Define calibration targets and tolerances for spreads, depth, volume, volatility, price impact and recovery before fitting. Separate calibration and held-out dates/instruments; preserve the uncalibrated synthetic baseline.

Gate: data quality and coverage are documented; seeded calibration is reproducible; comparison reports expose misses and uncertainty, not only fitted successes. Use held-out evidence to limit claims to the measured venue/data regime. If suitable data is unavailable, record calibration as blocked and keep the market explicitly synthetic. Existing diagnostics do not constitute empirical validation.

### 19.7 N6 — Snapshot resume and controlled branching (deferred; enable only for a concrete study or recovery need)

Current replay resets and reruns; arbitrary checkpoint resume and branching are not implemented. If prioritized, persist versioned complete component state, scheduler/phase/sequence, delivery queues, accounts/obligations, actor/observer state, RNG state or derivation position, and model-call cursor/budgets. Add explicit parent/prefix lineage and branch intervention metadata. Recorded-prefix replay and a new live continuation are different execution modes; never dispatch an already recorded request again implicitly.

Gate: uninterrupted versus checkpoint/resume fixtures match exactly at supported transaction boundaries, including delayed delivery, settlement, recall, model calls and failed/incomplete writes. Branch siblings cannot mutate one another; restore rejects corruption or incompatible schemas/source; pre-divergence behavior matches the parent and post-divergence inputs/costs remain auditable. All descendants stay in one evaluation split. Do not describe branching or a branch-tree UI as available before these gates pass.

### 19.8 Order, decision boundaries and execution discipline

Default order: N0 live target/oracle and detector pilot, then N1 acceptance closure; N2 matrix plus N3 reporting, with N4 profiling before large-scale execution. N2/N3/N4 preparation may proceed independently while N0 waits on configuration, but cannot stand in for live acceptance. N5 calibration and N6 snapshots need a specific study/recovery justification. More venues, iceberg/pegged orders, derivatives/FX, extra packs, advanced monitoring and branch-tree UI stay deferred unless they answer a concrete research need. This addendum does not authorize live spending or start the listed implementations.

For each started item: record requirements/dependencies/deliverables and measurable acceptance criteria before coding; implement concise changes respecting framework/pack/experiment boundaries; run normal, boundary, invalid-input and failure-path tests; perform at least two distinct correctness and integration/adversarial bug sweeps; fix findings and re-review substantive fixes; persist commands, results, decisions and remaining limitations. Advance automatically only after that item's gate passes. Never weaken assertions, replace required behavior with stubs or confuse a favorable experimental outcome with correct implementation.
