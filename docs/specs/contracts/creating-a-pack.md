# Creating a scenario pack

For readable run results and communication content, implement the optional
[outcome and communication hooks](../../outcome-presentation.md). Keep domain
definitions in the pack; the framework renders the returned sections and tables.

For framework-managed LLM calls, tools, custom agents, and loops, use the
[agent runtime API](../../agent-runtime.md). The pack supplies domain prompts and
model profiles; the framework supplies system prompts and model invocation.

For persisted metrics and critical/archive publication, use the
[analysis projection API](../../critical-analysis.md#framework-and-pack-api).
Packs own measurement formulas, labels, state facts, and optional compact domain
records. The framework owns storage, indexing, shared content, archive jobs and
chart queries. Experiment configuration selects the publication policy.

**Implementation specification for an AI coding agent. Reviewed 2026-11-28 against
the public interfaces in this checkout.** Implement the contracts below, not the
older class diagrams in the original design exports. Read this guide together
with [the UI payload contract](scenario-presentation.md) and the executable counter
example. If source and documentation differ, investigate and update the contract;
do not invent a method or silently bypass a missing capability.

Deliver an installable pack, validated minimal configuration, domain tests,
recording/replay evidence, presentation tests, a README documenting assumptions
and units, and a review log with two distinct passes. Work in these stages:
define domain and visibility contracts; implement deterministic mechanics;
add optional policies/interventions; define saved evidence and presentation;
validate the installed workflow and both applicable recording paths. Finish each
stage before expanding it. A generic JSON dump is not a finished domain UI.

A pack is an installed Python package. It implements framework interfaces and registers a `ScenarioPlugin` subclass through a `quorum.scenarios` entry point. **Do not edit the runner, CLI, engine or discovery code to add a pack.** Pack code owns domain configuration, state transitions, policies, views, model prompts, exports and experiment definitions.

The executable [counter example](../../../examples/counter-pack) is a separate distribution with no imports from the bundled packs. Its [implementation](../../../examples/counter-pack/src/quorum_counter/__init__.py) demonstrates the required methods, an optional custom scheduler, exports, paired arms, reporting and analysis. The [extension tests](../../../tests/core/test_extensions.py) exercise this package through discovery and the CLI.

## 1. Decide whether this needs a new pack

For cooperating-agent tasks, prefer composition with the
[cooperative runtime](cooperative-extensions.md) instead of copying its lifecycle.
Keep task rules, domain evidence, specialized presentation and experiment arms in
the task extension. Scheduling and the deterministic coding fixture demonstrate
this separation through distinct installed scenario entry points.

Use another configuration when the existing pack already implements the necessary state, actions and rules. Add a policy to a pack when only participant decisions change. Create a new pack when the domain state or transition rules change. An experiment can wrap an existing pack, as E1 wraps the market, while exposing its own plugin. Neither the underlying pack nor framework should import the wrapper.

Write down the domain invariants, legal actions, actor-visible information, event timing, termination rules and metrics before coding. Specify all units and edge cases. No framework default supplies economic or experimental semantics.

## 2. Create and install the package

Use this layout, changing the package and scenario names:

```text
my-pack/
  pyproject.toml
  src/my_pack/
    __init__.py
    py.typed       # publish annotations to downstream type checkers
    plugin.py
    config.py
    types.py
    scenario.py
    agents.py       # optional
  configs/minimal.yaml
  tests/
```

Declare the entry point in **your package's** `pyproject.toml`:

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "my-quorum-pack"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = ["quorum-sim>=0.1.0"]

[project.entry-points."quorum.scenarios"]
my_scenario = "my_pack.plugin:MyPlugin"

[tool.hatch.build.targets.wheel]
packages = ["src/my_pack"]
```

The entry point references a concrete, zero-argument **class inheriting `ScenarioPlugin`**, not an instance or a function. The entry-point name is the YAML `scenario` value. Unknown names, duplicate names, broken imports and wrong class types fail explicitly. Discovery loads the selected provider only. Python extensions are trusted local code, not a sandbox.

Install into the same environment that runs Quorum. From the Quorum checkout, the supplied example can be installed and exercised with:

```powershell
uv sync --locked
uv pip install --python .venv/Scripts/python.exe --no-deps -e examples/counter-pack
.venv/Scripts/python.exe -m quorum validate --config examples/counter-pack/counter.yaml --output runs/counter
.venv/Scripts/python.exe -m quorum run --config examples/counter-pack/counter.yaml --output runs/counter
.venv/Scripts/python.exe -m quorum replay --run runs/counter
```

On POSIX, use `.venv/bin/python`. These commands use the environment directly because a subsequent exact `uv sync` can remove packages absent from the root lockfile. For a durable application environment, declare the external pack as an application dependency and regenerate its lockfile. Quorum is currently a private project: install its checkout or wheel before installing an external pack; do not assume a public index release exists.

## 3. Define strict configuration and immutable records

Subclass `StrictConfig` for domain settings. It forbids unknown fields and coercion and freezes the model. Add explicit bounds and cross-field validators. Use frozen, keyword-only dataclasses inheriting `Record` for setup, state, actions, events, observations, decisions and metrics. Records must contain supported immutable values; use tuples instead of lists and mutable dictionaries.

`RunConfig` supplies `scenario`, `scenario_params`, `run_id`, `episode_id`, `engine` and `actors`. Each configured actor must explicitly name its `policy`: the framework does not assume a scripted policy. `ActorConfig.params` and nullable `latency_us` are interpreted by the pack; resolve effective defaults before recording. Generic `EngineConfig.recording_path` defaults to `runs/run`.

Register every record type with `registry.codec.register(...)`, every action kind with `registry.action(...)`, and every emitted domain-event kind with `registry.event(...)`. Use a pack-specific prefix for action and event names. `core_registry()` provides framework schemas and actions; do not replace or re-register them. Register a setup record even if the domain has no settings.

## 4. Implement `ScenarioProtocol`

Implement the interface in `quorum.core.contracts`; explicit inheritance is supported and documents the contract. All methods are required:

| Method | Responsibility |
|---|---|
| `initialize(config, context)` | Create deterministic initial state from the registered setup record and seed/start/end context. |
| `initial_schedule(state)` | Return initial `ScheduledRequest` records, or `()` when none are needed. |
| `view_for(state, actor_id, as_of)` | Construct only the information this actor may see at this simulated time. |
| `validate(state, command)` | Return `ValidationResult`; reject illegal commands without mutation. |
| `transition(state, command)` | Return `TransitionResult` with new state, domain events and scheduled consequences. |
| `assert_invariants(state)` | Raise on invalid domain state; enforce conservation, bounds and consistency. |
| `metrics(state, events)` | Return a registered immutable metrics record. Even an empty domain needs an explicit metrics type. |
| `serialize_state(state)` | Provide the protocol's immutable state representation. Current engine snapshots encode the committed state directly, so the state itself must be codec-compatible. |

The engine controls command/event identity, authenticated actors, phase processing, transactions and recording. Return scheduled consequences instead of modifying the engine queue from domain hooks. Use `failure_reason` for an explicitly committed diagnostic failure. Keep state and randomness out of module globals and mutable policy closures. Simulation time comes from the framework, not wall-clock time.

## 5. Implement the plugin and assemble the engine

Subclass `ScenarioPlugin` from `quorum.core.extensions`:

- **`validate(config)` is required.** Validate scenario settings, actor policies/parameters and cross-field rules. Return your parsed settings if useful. Do not write files or contact providers.
- **`build(config, recorded=None)` is required.** Create a fresh registry, register schemas and the scenario factory, construct optional components, and return a fresh `Engine`. Use the supplied run/episode IDs and engine configuration. When `recorded` is not `None`, build replay-only model gateways; an empty tuple still means replay.
- **`resolve(config)` is optional.** Return a `RunConfig` with explicit domain/policy/effective-latency defaults. The default validates and returns the input unchanged. Preserve scenario identity. The runner records the selected output path itself.

The essential assembly is:

```python
registry = core_registry()
# Register all pack records, actions and events here.
registry.scenario(config.scenario, Setup, MyScenario, artifacts=self)
return Engine(
    config.engine, registry, config.scenario, setup,
    namespace=config.run_id, episode_id=config.episode_id,
    actors=bindings, models=gateway, observers=observers,
    scheduler=custom_scheduler,
)
```

Use `actors=()`, `models=None`, `observers=None` and `scheduler=None` for omitted components. `artifacts=self` connects the plugin's artifact interface; without this registration hook, direct engines export no pack-specific files. You may supply a separate object implementing `ArtifactExporter` instead.

Artifact names cannot collide with framework files, case-insensitively. This
includes storage-owned `final_state.json`, `manifest.initial.json`,
`manifest.final.json`, `timing.json` and `recording.raw.jsonl`, as well as the
standard runner manifests, journals, results, metrics and summary. Use a
pack-specific name for additional exports.

## 6. Choose optional components and understand the defaults

For named spaces, static membership, versioned routes, delayed/redacted views and
provenance, see [information spaces](information-spaces.md). Configure
`engine.information_spaces` and emit `SpaceWrite`; no new plugin interface is
required. This is opt-in. Legacy scenario views and direct deliveries continue to
work, so remove duplicate legacy feeds deliberately when migrating a pack.

### Required information design

Every pack specification affecting knowledge, communication, or behavior must
declare an information-space/channel matrix before defining its policies:

| Required choice | What to specify |
|---|---|
| Sources and facts | System-only originals, public projections, private facts, and untrusted agent messages |
| Access | Explicit readers, actor writers, system-write permission, and observer access |
| Routes | Source/destination, allowed item kinds, ordered transforms, simulated delays, and route versions |
| Decision inputs | Delivered items selected for each policy/model, bounds, and any remaining legacy observations |
| Feedback and memory | When fills/rejections become visible; authoritative facts versus private reported beliefs |
| Interventions | Authorized pending targets and causal effect on downstream delivery; membership alone is insufficient |
| Evidence | Source/projection lineage, recorded views, prompt selection, and reproducible continuation |

Public/group spaces use explicit reader lists; `private` means exactly one reader.
Routes are disclosure grants and must be reviewed independently of writer lists.
Use separate factual and notebook spaces when permissions differ. A route-kind
filter is not a substitute for removing sensitive fields; current redaction is
top-level only. Generic actor space writes do not invoke scenario validation.

For legacy packs, document the direct-delivery equivalent and why it remains;
do not claim space enforcement for data supplied outside that path. For new
space-backed channels, test wrong-reader/writer access, pending versus delivered
items, nested-field leakage, route duplicates, holds, and the absence of a legacy
bypass. Recorded researcher exports must never become agent inputs by accident.
See the [memory proposal](../proposals/agent-memory.md) for deferred retention and
notebook requirements; merely configuring spaces does not implement them.

| Extension | How to provide it | Framework behavior when omitted |
|---|---|---|
| Actor policies | Bind a framework `RuntimePolicy` with a custom or generic agent, or implement legacy `AgentPolicy.decide(view, context)`; supply `ActorBinding` objects (import `from quorum.core.agents import ActorBinding`; immutable `AgentView`, `DecisionContext`, and `Proposal` come from `quorum.core.contracts`). | Empty actor bindings mean no automatic decision ticks. Scenario-scheduled events still run. Configured actors are not automatically bound: the plugin must validate and assemble them. |
| Decision scheduling | With actors, the engine emits `core.decide` at start and then every `decision_interval_us`. Use scenario requests for domain-specific timers. | Without actors, no decision loop is scheduled. Views are frozen first; sorted actor IDs are permuted by the deterministic `actor_order` RNG stream for that episode/decision, then proposals retain their within-actor order. |
| Actor latency | Set `ActorBinding.latency_us`; resolve pack/config overrides yourself. | A binding defaults to one simulated microsecond. The core config's `None` is an unresolved value, not an automatic broker/default-policy rule. |
| Action feedback | Set `ActorBinding.feedback_latency_us`; optionally set `feedback_space_id` to a system-writable source so receipts follow its routes. | `None` produces no automatic command-receipt delivery. Without a feedback space, enabled feedback uses legacy direct private delivery. |
| Model execution | Supply `ModelGateway`, registered response schemas and an adapter implementing `ModelAdapter`. Policies receive the narrower `ModelClient` interface. | No gateway means `context.models is None` and no model calls. Engine model budgets default to zero calls/tokens. No live adapter is selected automatically. |
| Model error fallback | Framework `RuntimePolicy` records failed turns and releases no actions; custom agents can explicitly finish a domain fallback. | There is no automatic domain action fallback; the gateway returns typed results/errors. Choose and test the pack's behavior on invalid, refused, timed-out or budget-denied calls. |
| Observers/interventions | Supply `ObserverRuntime` with `ObserverBinding` policies implementing `ObserverPolicy`, plus named `Projection` allowlists. | Empty runtime: no observers, notifications or holds. No detector/oracle is installed automatically. |
| Message delivery | Emit framework delivery envelopes with permitted recipients, availability times and stream keys. | The delivery state starts empty. No domain news, feeds or communications are synthesized. Existing generic delivery/hold mechanics remain available. |
| Scheduler | Supply a fresh object implementing `SchedulerProtocol`, or subclass `Scheduler`. | Deterministic heap scheduler ordered by `(due_time_us, phase, sequence)`; see the next section. |
| Pack artifacts | Implement `ArtifactExporter.artifacts(engine)` and register it via `registry.scenario(..., artifacts=...)`. | No extra files. Runner recordings still contain the standard manifest, resolved config, journals, events, result, metrics and `summary.md`. |
| UI descriptions | Override `presentation()` with versioned `ScenarioPresentation`. | Generic evidence access; no inferred domain outcomes. |
| UI explanation | Override `explain(records)` and declare `summary_artifact`. | Scalar outcome cards can still be supplied through presentation metric descriptors; no automatic scientific comparison. |
| Snapshot-backed charts | Override `series(config)` and `series_points(snapshot, key)`. | Only explicitly bound metric-series artifacts are chartable. Arbitrary JSON/CSV exports do not automatically become charts. |
| Paired arms | Override `ScenarioPlugin.arms(config)` with `ArmSpec` objects. | `experiment` fails clearly before creating its output directory; no toy/control arms are assumed. |
| Custom config workflow | Override `run_study(path, live=False)` for pack-specific orchestration selected by `q`. | Unsupported custom studies fail explicitly; ordinary runs and framework paired experiments still work. |
| Experiment report | Override `report(path, manifest)`. | `report` fails as unsupported; it does not assume any other pack's metrics. |
| Backend experiment report | Override `report_data(manifest, read)`. | Generic `report.json` containing run entries and their recorded `metrics.json`; this is separate from directory reports and UI explanations. |
| Named analyses | Override `analyze(name, config, output, execute)` and call the supplied `RunExecutor` for recorded sub-runs. | `analyze` fails clearly for unsupported names. The old `sensitivity` command is a compatibility alias for the analysis named `sensitivity`. |
| Extra source/resources | Override `source_roots()` and include `super().source_roots()` plus extra files or Python package roots. | Replay fingerprints all `.py` files under the plugin's top-level package, plugin class, entry point and provider distribution version. Non-Python resources and separately packaged dependencies require explicit inclusion and pinned application dependencies. |
| Commit sink | Supply an object implementing `CommitSink` when embedding the engine directly. | A bare `Engine` keeps commits in memory and writes no files. `run_config`/CLI attaches `RunRecorder`; custom sinks are unnecessary for normal packs. |

`provenance()` is also overridable, but normally retain its implementation and
extend `source_roots()` instead. Removing source identity would weaken replay.
These are all plugin hooks currently declared in `core/extensions.py`; the next
sections distinguish their outputs from engine protocols and storage records.

Metrics, scenario state, validation and schema registration are **required**, not optional components with hidden market defaults. Core delivery, transaction semantics and recording formats are framework facilities, not replaceable scenario plugins.

## 7. Add domain timers or a custom scheduler

Most packs need custom **scheduled events**, not a new queue implementation. Return `ScheduledRequest` objects from `initial_schedule` and `transition` for sessions, settlement, news, resource production or any other domain timer. The default scheduler already handles these without knowing their meaning.

If queue behavior itself needs customization, subclass `Scheduler` or implement `SchedulerProtocol`. The interface requires `config`, `namespace`, `time_us`, `phase`, `next_sequence`, `processed_events`, and `schedule`, `peek`, `pop`, `snapshot`, `fork`.

Default semantics:

- Time is integer microseconds; the execution horizon is `[start_time_us, end_time_us)`.
- Phases are `CONTROL`, `SESSION`, `DELIVERY`, `DECISION`, `ACTION`, `MODERATION`, `METRICS`, in that order.
- Same-time/phase work is ordered by its monotonic insertion sequence. Command IDs use the run namespace and sequence.
- Scheduling in the past or an earlier phase at the current time fails.
- `pop()` returns `None` for an empty queue or a next event at/after the horizon. Future work stays pending.
- Exceeding `max_events` while executable work remains fails explicitly.
- Each engine step operates on `fork()`. A committed transaction replaces the queue only after validation and sink acceptance.

Custom schedulers must preserve causal time/phase rules, unique IDs, deterministic ordering, horizon/event-budget behavior and transactional isolation. Return an independent candidate from `fork()`, including all mutable custom state. The base implementation retains subclass type and deep-copies subclass state; a specialized fork may optimize this if it preserves isolation.

Expose every behavior-affecting piece of queue state in `snapshot()`. For additional state, subclass the frozen `SchedulerSnapshot`, register that record with the codec, and return it. Engine snapshots include it in state hashes and replay. The provided `CountingScheduler` adds transactionally isolated history without changing event order; use it as an example of the extension mechanics, not a claim of another scheduling algorithm.

Pass the fresh scheduler to `Engine(..., scheduler=...)`. It must match the engine's configuration and namespace and start at initial time/control phase with an empty queue and zero counters. The engine checks these base fields; custom initial state is your responsibility. A fork that returns the live queue is rejected. Unregistered snapshot types are rejected by runner construction before a recording directory is created. This is reset replay, not checkpoint resume.

Test a custom scheduler independently: equal-time order, phase boundaries, horizon, max-event exhaustion, rejected scheduling, fork isolation including nested state, transition/sink failure rollback, snapshot hashing, and fresh-process replay. A Python protocol documents the contract; it cannot prove an arbitrary implementation respects it.

## 8. Add experiment capabilities if needed

`arms(config)` defines arm IDs and configuration overrides. The generic experiment runner deep-copies inputs, pairs episode seeds, rejects arm seed replacement, generates fresh run IDs/directories, and retains pending/running/completed/failed status for every attempt. Your pack must define scientifically meaningful arms and reports; the framework cannot infer them.

`report(path, manifest)` owns pack-specific metrics interpretation and missing/failure handling. Preserve null, negative and zero effects. Do not turn a correctly implemented null result into an implementation failure.

Use named analysis for procedures that are not paired experiments:

```powershell
.venv/Scripts/python.exe -m quorum experiment --config examples/counter-pack/counter.yaml --seeds 0:2 --output runs/counter-paired
.venv/Scripts/python.exe -m quorum report --experiment runs/counter-paired
.venv/Scripts/python.exe -m quorum analyze --analysis single --config examples/counter-pack/counter.yaml --output runs/counter-analysis
```

Artifact exporters return a `dict[str, str]`; names must be flat portable filenames starting with an ASCII letter/digit and containing only letters, digits, dots, underscores or hyphens. Reserved framework filenames, Windows device names, trailing dots/spaces and case-insensitive collisions are rejected before artifact writes. Do not include wall-clock timestamps or other nondeterministic content: replay regenerates and compares exports exactly.

## 9. Verify provenance and replay

Use `quorum.runner.run_config` and `replay_config` for the normal extension path. They attach extension provenance and validate snapshots in addition to generic framework source/config/environment checks. Changing a pack source file, provider version or entry-point identity invalidates exact replay; keep the original environment for historical recordings. Core refactors likewise invalidate old source fingerprints; do not suppress that check.

For templates, configuration resources or code in another package, extend `source_roots()`. Directory roots include Python files only; add non-Python resources as explicit file paths. Pin external dependency versions in the application environment. Default provenance is not an automatic hash of every transitive dependency or external service.

If you assemble `Engine`/`RunRecorder` directly instead of using the runner, you own the composition and must attach equivalent `engine.implementation` provenance on both recording and replay builds. Built-in framework fingerprinting alone cannot discover arbitrary external components. A recorder must attach to a fresh engine with no existing sink or model calls.

## 10. Pass the pack acceptance gate

Before treating the pack as usable:

1. Validate a minimal YAML profile and confirm invalid settings, actors and impossible timing fail before output creation.
2. Test normal transitions, boundaries, invalid inputs, failure paths and invariants against independent expectations.
3. Test actor-visible data, delivery delays, observer projections and model failure behavior when applicable.
4. Run through the installed CLI, then replay in a fresh process without provider/network calls. Change source and corrupt artifacts to verify rejection.
5. Test optional capabilities and the unsupported/default paths. Test every custom scheduler requirement above.
6. Perform two distinct reviews: correctness/state/order/coverage, then integration/adversarial input/privacy/determinism/replay. Fix findings and rerun affected checks; review substantive fixes again.
7. Record commands, results, reviewed areas, findings, fixes and remaining limitations in your pack's progress file. Do not replace missing functionality with skipped tests or undocumented stubs.

From Quorum, run `uv run --locked pytest -q tests/core/test_extensions.py` for the reference contract tests. Quorum publishes a `py.typed` marker so downstream strict type checks can inspect its interfaces. Type-check your pack too (for example, `mypy --strict src/my_pack`). Add your own domain tests; passing the counter example says nothing about the correctness of a new market or other domain model. Run `uv run --locked ruff check .` and `uv run --locked mypy src` for framework changes. See [refactor evidence](../../framework-extension-refactor.md) and the [framework API](agent-api.md) for the implemented boundary and audit record.

## 11. Exact interface reference for implementation agents

Python annotations below describe public contracts; import their types from the
linked modules. A `Protocol` is structural, whereas `ScenarioPlugin` requires
actual inheritance. Optional hooks have usable defaults or explicit unsupported
errors, not abstract requirements.

| Plugin method | Signature and result |
|---|---|
| Required validation | `validate(config: RunConfig) -> object`; reject invalid input, return pack settings if useful |
| Required construction | `build(config: RunConfig, recorded: tuple[ModelCallRecord, ...] \| None = None) -> Engine` |
| Resolution | `resolve(config: RunConfig) -> RunConfig` |
| Export | `artifacts(engine: Engine) -> dict[str, str]`; only used when registered as the scenario exporter |
| Presentation | `presentation() -> ScenarioPresentation \| None` |
| Interpretation | `explain(records: list[dict[str, Any]]) -> dict[str, Any] \| None` |
| Series catalog | `series(config: dict[str, Any]) -> list[MetricDescription]` |
| Snapshot decoder | `series_points(snapshot: dict[str, Any], key: str) -> list[dict[str, Any]] \| None` |
| Experiment conditions | `arms(config: RunConfig) -> list[ArmSpec]` |
| Custom workflow | `run_study(path: Path, *, live: bool = False) -> int`; return 0 on success, 1 on a completed failed gate, 2 on command/configuration failure |
| Directory report | `report(path: Path, manifest: dict[str, Any]) -> Path` |
| Backend report | `report_data(manifest: dict[str, Any], read: Callable[[dict[str, Any], str], str \| None]) -> dict[str, str]` |
| Named directory analysis | `analyze(name: str, config: RunConfig, output: Path, execute: RunExecutor) -> Path` |
| Fingerprint inputs | `source_roots() -> tuple[Path, ...]` |
| Implementation identity | `provenance() -> dict[str, Any]`; normally inherit |

The backend report reader accepts a run entry from `manifest['runs']` and a
logical artifact filename. It returns recorded text or `None`, not a filesystem
path. Return report filenames and text. Directory `report()` is allowed to read
the directory supplied by that directory workflow. Do not use directory paths in
the backend report or UI hooks. `RunExecutor(config, output) -> RunResult` is the
provided recording runner for directory analyses, not a backend-writing callback.

The exact required scenario signatures are:

```text
initialize(config: Record, context: InitialContext) -> Record
initial_schedule(state: Record) -> tuple[ScheduledRequest, ...]
view_for(state: Record, actor_id: str, as_of: int) -> AgentView
validate(state: Record, command: CommandEnvelope) -> ValidationResult
transition(state: Record, command: CommandEnvelope) -> TransitionResult
assert_invariants(state: Record) -> None
metrics(state: Record, events: tuple[EventEnvelope, ...]) -> Record
serialize_state(state: Record) -> Record
```

Boundary types are in [core/contracts.py](../../../src/quorum/core/contracts.py):

- `InitialContext`: `seed`, `start_time_us`, `end_time_us`.
- `AgentView`: `actor_id`, `as_of_time_us`, `public_data=()`, `private_data=()`;
  each data entry is a registered `Record`. Authorization belongs in `view_for`
  and delivery/space configuration, not in later UI hiding.
- `Proposal`: `kind`, registered `payload`, `client_action_id`. Never add actor,
  sequence, phase or priority overrides to an agent's output.
- `CommandEnvelope`: framework-controlled command ID, authenticated actor (or
  `None` for system commands), due time, phase, sequence, causal ID, kind, payload,
  optional client action ID. Validate ownership using the envelope actor.
- `ValidationResult(accepted=True)` has no failure reason; a rejection uses
  `accepted=False, reason_code='stable_code'`.
- `TransitionResult`: `next_state`, `events=()`, `scheduled_requests=()`,
  `failure_reason=None`. Events are `DomainEvent(kind, payload)`; consequences
  are `ScheduledRequest(due_time_us, phase, kind, payload, actor_id=None,
  causal_id=None, client_action_id=None)`. These records use keyword arguments.
- `EventEnvelope`: framework event ID, `time_us`, phase, sequence, causal ID,
  kind, registered payload and optional actor. Do not assign domain event IDs.

Optional collaborators have separate contracts:

| Collaborator | Contract and composition |
|---|---|
| Policy | `AgentPolicy.decide(view: AgentView, context: DecisionContext) -> list[Proposal]`; context exposes `time_us`, `decision_index`, scoped `rng`, and optional `models` |
| Policy binding | `ActorBinding(actor_id, policy, latency_us=1, feedback_latency_us=None, feedback_space_id=None)`; validate config-to-binding correspondence in the plugin |
| Model client | `ModelClient.complete(request: ModelRequest) -> ModelResult`; use the bound client from decision context |
| Provider adapter | `ModelAdapter.complete(request: ModelRequest, timeout_seconds: int) -> AdapterResponse`; adapt transport only, not agent decisions |
| Observer policy | `ObserverPolicy.observe(observation: Observation) -> tuple[HoldRequest, ...]` |
| Observer input | `Observation(time_us, items, holdable_message_ids=())`; only those message IDs may be held |
| Observer assembly | `ObserverRuntime(bindings=(), projections=())`; `ObserverBinding(observer_id, policy, inputs: frozenset[str], access='observable', shadow=False)` |
| Projection | `Projection(kind, project: Callable[[EventEnvelope], Record \| None], access='observable')`; `privileged` data requires privileged observer access |
| Scheduler | See section 7 and [scheduler.py](../../../src/quorum/core/scheduler.py); supply every state field and method, not just `schedule` |
| Information spaces | Register record payloads and use the configured core write/delivery path; exact configuration and `SpaceWrite` fields are in [information-spaces.md](information-spaces.md) |

`ModelRequest` contains `RequestKey`, provider/model, prompt version/text,
registered output schema name, input/output token ceilings and temperature in
thousandths. Use the gateway's schema registry and bound request identity; see
[models.py](../../../src/quorum/core/models.py) and a bundled model policy for assembly.
`AgentModelRequest` extends the JSON request with `system_prompt` and typed
user/assistant `history`. Framework agents create it through `turn.call_llm`;
packs should not duplicate environment or system-prompt assembly. Custom agents
may await intermediate calls and must explicitly finish. `AgentStep` is the
portable looping protocol, not a provider-native function-call API.
`AdapterResponse` contains text and optional token counts/model version.
`ModelResult` contains status, optional typed output/raw text/usage/version.
Handle `timeout`, `provider_error`, `schema_error`, and `budget_exhausted` explicitly.
Use a fake adapter for offline tests. Prompts must use permitted observations;
replay must never instantiate a live client or query a provider.

Gateway construction is `ModelGateway(budget, codec, output_types, adapter=None,
recorded=None, record_sink=None, allow_live=False)`. `output_types` maps schema
names to registered `Record` classes. Leave `record_sink` unset for the normal
runner, which attaches its recorder. Pass `adapter=None` whenever `recorded is
not None`; an empty replay tuple must not fall through to live execution. Set
explicit nonzero budgets for model profiles and document retries/fallbacks.

`RequestKey` fields are `run_id`, `actor_id`, `decision_index`, `purpose`,
`attempt=1`. Bind run identity into the policy at construction; use the current
view actor and decision index. The decision-scoped client rejects a mismatched
run/actor/turn. Let the gateway allocate retry attempts rather than disguising a
retry as another decision. Transport timing is wall-clock operational evidence,
not simulation time or deterministic domain state.

`ArmSpec(arm_id, overrides={})` uses deep configuration merges. Overrides must
refer to existing resolved keys; an arm cannot replace `engine.seed`. Define
defaults in `resolve()` before applying optional-arm overrides. A valid pair
needs scientifically comparable configuration, not merely matching seed numbers.

## 12. Specify exactly what gets saved

Distinguish three workflows. A bare `Engine` is in-memory. Directory `quorum run`
uses `RunRecorder` and produces a standalone replay directory. Backend
`quorum store run` uses `EngineRuns` and makes a run queryable by the explorer.
The UI does not crawl arbitrary directory recordings. The framework-level `q`
command executes ordinary run YAML for any installed pack through storage.
It also accepts a framework paired-experiment envelope or delegates a custom
study through the selected pack. Install the pack into both runner and UI
server environments. See [config formats](../../config-reference.md#config-only-framework-command).

For backend execution after installing the pack, use the same validated run YAML:

```text
quorum store validate --config my-pack/configs/minimal.yaml --storage-config config.yaml
quorum store run --config my-pack/configs/minimal.yaml --storage-config config.yaml
quorum store replay --run RETURNED_RUN_UUID --storage-config config.yaml
```

Use your actual deployment file instead of `config.yaml`. A run UUID identifies
backend evidence; it is not the directory path expected by `quorum replay --run`.

| Data | Pack customization | Automatic recording / UI behavior |
|---|---|---|
| Resolved settings | Define strict `scenario_params`, actor settings and `resolve()` | Saved configuration and provenance; technical evidence |
| World state | Immutable registered state returned by initialization/transitions | Committed state hashes and final snapshot; no automatic full snapshot at every event |
| Events | Emit registered `DomainEvent` payloads with stable kinds | Commit journal and recorded timeline; use `event_labels` for readable names |
| Agent observations/actions | Define permitted `AgentView` records and proposals | Core decision evidence retains frozen views and proposed actions; no invented reasoning |
| Messages and spaces | Configure recipients, delays, membership and transformations; emit core publications/writes | Recorded delivery/hold/projection evidence, independently of domain views |
| Model evidence | Version prompts and response records; route calls through the gateway | Request/result artifacts, status and available usage; unknown cost remains unknown |
| Final metrics | Return a registered metrics record from `metrics()` | Directory `metrics.json` is codec-encoded; backend also publishes `engine.metrics` and top-level fields whose exact type is `int` or `float` |
| Additional scientific exports | Return deterministic text in `artifacts()` | Downloads; not automatically promoted to metric rows, plots or summaries |
| Outcome cards | Declare scalar descriptors or interpret a named JSON artifact | Labels, values, units, scope, meaning and unavailable reasons from the pack |
| Sampled series | Retain samples in registered state and implement chart hooks | Catalog from config; latest pinned snapshot decoded only when series requested |
| Extra stored metrics/state/checkpoints | Application integration through `StorageBackend` typed methods | Requires explicit recording and artifact/commit binding; not a plugin lifecycle hook |

For the standard backend projection, metric definitions use namespace equal to
`config.scenario`, field name as name/key, version `"1"`, framework fingerprint
as code hash, and units `"scenario-defined"` (or `"structured"` for `engine.metrics`).
Metric results use the final committed sequence, default empty scope/parameters/
horizon objects, and the default secondary role. Nested fields, booleans, strings,
ratios derived from multiple fields, and custom metric versions are not flattened
automatically. Declare human units/meaning in presentation; use a summary artifact
for richer scientific results. Do not imply that a presentation label changes
the stored definition or performs unit conversion.

For example, return `Metrics(completed_jobs=7)` as a registered record, and declare
`MetricDescription(key='completed_jobs', label='Completed jobs', units='jobs',
scope='Full recorded run', description='Jobs completed before the horizon.')`.
The key must match the actual field. For a derived success rate, export the
numerator, denominator, window and resulting rate in a versioned JSON artifact;
validate and explain it in the pack. A CSV filename alone carries no UI semantics.

Backend execution writes a local durable raw stream, then ingests it and publishes
final projections. During recording, pending raw evidence is not a live query feed.
Do not bypass this path with SQL, S3, private backend fields or per-transition
filesystem writes. See [raw-recording.md](../../raw-recording.md) for recovery semantics.

There is no plugin hook to selectively disable standard commit/model evidence,
choose arbitrary snapshot cadence, inject custom storage metadata, or register a
new browser renderer. Adding such facilities is separate framework work requiring
an explicit contract. An application adapter can use `record_state(StateRecord)`
and the other public storage operations, but must preserve commit ownership,
idempotency, access, revision and replay invariants. A checkpoint record is not
an executable restore point. Never weaken replay to accommodate nondeterministic
exports or unrecorded state.

The ordinary backend adapter marks raw engine events as `researcher-only`; they
may contain multiple agents' observations. The current explorer is an authenticated
researcher tool, not an agent-facing access-control boundary. An advanced adapter
can supply `ArtifactSpec` kind/media type/content version/access/metadata,
`MetricDefinition` units/direction/version, `MetricResult` scope/parameters/horizon/
role/series binding, and `StateRecord` kind/subject/commit/artifact identity through
the public backend API. Those schemas do not grant arbitrary packs extra access or
make new renderer types appear. See [storage models](../../../src/quorum/storage/models.py).

For long histories, decide sample cadence and retention as part of the scientific
contract. Retaining every observation in immutable state increases copy, hash,
snapshot and chart-decoding costs. UI pagination limits rendering, not the cost
of constructing your pack's history. Never silently drop samples needed by the
declared metric or claim unrecorded intermediate states.

## 13. Implement a relevant, conservative UI

Follow the complete field contracts and examples in
[scenario-presentation.md](scenario-presentation.md). The required design sequence is:

1. Specify the question, conditions, primary and secondary outcomes, units,
   observation windows, validity prerequisites and sources. Identify which values
   are directly recorded and which are calculated by a pure pack function.
2. Implement `presentation()` for supported stored scenario versions. Condition
   keys must match stored `Run.arm`; `store run` defaults to `default`, while
   paired experiments use `ArmSpec.arm_id`. YAML condition fields do not by
   themselves populate the generic run arm. Experiment `scenario_version`
   defaults to `"1"`; it is distinct from record `schema_version`, distribution
   version, metric version and pack-specific configuration versions.
3. Use scalar descriptors for compatible stored fields. Use `summary_artifact`
   and `explain()` for aggregate/derived measures and paired scientific claims.
   Export strict JSON with an explicit schema/metric version. Do not treat missing
   values, failed runs or incomplete windows as zero, or completion as validity.
4. Declare chart keys from configuration only. Decode only a requested recorded
   snapshot. Never build an engine, rerun simulation or call a model to fill gaps.
5. Test generic fallback, unsupported versions, no artifacts, malformed artifacts,
   single-run views, missing/duplicate conditions, zero/negative outcomes, mismatched
   seeds/configuration/runtime, partial/error runs, and actual parentage. Labels
   must remain meaningful without knowledge of internal field names.
6. Review desktop/mobile overview, event selection, chart selection, comparison,
   technical downloads and stale-view behavior. Check request counts and bounded
   rendering, not just screenshot appearance. No network/provider/storage writes
   are allowed from presentation hooks.

The shared components are outcome cards, a single primary-measure condition
comparison, time-series plots, event/lineage lanes and technical evidence trees.
The current comparative layout emphasizes the first two pair statements and first
three pair cards; order those intentionally. It is not an arbitrary dashboard
DSL or support for custom HTML/JavaScript, maps, heatmaps or network renderers.
If the scientific question cannot be represented honestly in these components,
retain generic evidence and propose a reusable component instead of embedding
scenario-name checks in the shared frontend.

## 14. Two-review handoff checklist

### Compact event projections

Implement the optional pure `event_summary(kind, payload, config)` hook to return
`quorum.core.presentation.EventSummary`, or `None` for unsupported kinds.
`payload` is the recorded payload's codec `fields` mapping; nested records retain
their codec wrappers. No engine execution, provider calls, or storage reads belong
in this hook. Select domain-relevant fields and label their units in the pack.

The generic UI renders `title`, the `fields` label/value mapping, `items` text,
and optional `sections` directly, without expandable object layers. All values
are plain text. The original event remains in one collapsed technical panel.
For series, `MetricDescription.display_divisor` and `display_units` declare
presentation conversion without changing recorded points: USD minor-unit prices
use divisor 100 and display units USD. Pack-owned summaries similarly format money
in dollars; do not make the shared frontend guess units from field names. Timeline
labels use seconds, minutes, or hours consistently for the run's horizon. Exact
raw timestamps remain in the technical record; time-entry controls accept seconds.
Return `routine=True` only for events appropriate to hide in the default timeline;
the user can show them and sees the number hidden on each page. Unknown events
remain visible, and explicit event-type filters show routine events too.

For the vertical timeline, also supply categories, participant involvement,
visibility and recorded grouping hints through `EventSummary`. Implement optional
`state_facts` for initial/latest and agent-view comparisons. The complete fields,
grouping limits and snapshot rules are documented in
[the timeline contract](scenario-presentation.md#vertical-timeline-and-state-comparisons).

For `core.decided`, the framework summarizes participants, proposal counts and
policy-issue counts. It invokes the same hook for each proposed action's kind and
for `core.agent_view` with each recorded agent view. Use the latter to surface the
observations important to your scenario. These are recorded inputs, not inferred
reasoning. Zero-action decisions remain visible; a lack of proposals does not
prove an intentional hold. Previews are bounded; the raw record retains full data.

The market pack implements trade/order summaries and account/book observations;
E1 explicitly reuses those hooks with its nested market configuration. Shared UI
and services contain no market-specific field lists or currency assumptions.

**Review 1: contract and science.** Compare every implemented signature with the
source interfaces. Trace each card/series/summary backward to its actual artifact,
metric binding or snapshot. Check units, sample boundaries, missingness,
version compatibility, invariants, visibility and complete evidence requirements.
Verify both zero and adverse effects. Correct mistakes before integration review.

**Review 2: installed integration and cost.** Install the package separately,
discover only the requested entry point, validate/run/replay without a provider,
and exercise unsupported optional hooks. For UI support, execute through storage
and open the actual run, not a hand-built screenshot fixture alone. Test failure
and stale views, preserved source commit, exact timestamps, large evidence,
pagination and deferred reads. Test both storage backends when claiming both.

Record exact commands, counts, observed failures, fixes, reruns and limitations.
Do not claim a live-provider acceptance run from fake responses or an empirically
valid domain from passing software tests. Preserve provenance and version your
pack/configuration rather than changing old recordings to make new code pass.
