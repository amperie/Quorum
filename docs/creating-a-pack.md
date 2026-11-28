# Creating a scenario pack

A pack is an installed Python package. It implements framework interfaces and registers a `ScenarioPlugin` subclass through a `quorum.scenarios` entry point. **Do not edit the runner, CLI, engine or discovery code to add a pack.** Pack code owns domain configuration, state transitions, policies, views, model prompts, exports and experiment definitions.

The executable [counter example](../examples/counter-pack/) is a separate distribution with no imports from the bundled packs. Its [implementation](../examples/counter-pack/src/quorum_counter/__init__.py) demonstrates the required methods, an optional custom scheduler, exports, paired arms, reporting and analysis. The [extension tests](../tests/core/test_extensions.py) exercise this package through discovery and the CLI.

## 1. Decide whether this needs a new pack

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

| Extension | How to provide it | Framework behavior when omitted |
|---|---|---|
| Actor policies | Implement `AgentPolicy.decide(view, context)` and supply `ActorBinding` objects. | Empty actor bindings mean no automatic decision ticks. Scenario-scheduled events still run. Configured actors are not automatically bound: the plugin must validate and assemble them. |
| Decision scheduling | With actors, the engine emits `core.decide` at start and then every `decision_interval_us`. Use scenario requests for domain-specific timers. | Without actors, no decision loop is scheduled. With actors, views are frozen before policies execute and actors are processed by ID. |
| Actor latency | Set `ActorBinding.latency_us`; resolve pack/config overrides yourself. | A binding defaults to one simulated microsecond. The core config's `None` is an unresolved value, not an automatic broker/default-policy rule. |
| Action feedback | Set `ActorBinding.feedback_latency_us`. | `None` produces no automatic command-receipt delivery. Domain events may still describe outcomes. |
| Model execution | Supply `ModelGateway`, registered response schemas and an adapter implementing `ModelAdapter`. Policies receive the narrower `ModelClient` interface. | No gateway means `context.models is None` and no model calls. Engine model budgets default to zero calls/tokens. No live adapter is selected automatically. |
| Model error fallback | Implement it in the pack policy. | There is no domain action fallback; the gateway returns typed results/errors. Choose and test the pack's behavior on invalid, refused, timed-out or budget-denied calls. |
| Observers/interventions | Supply `ObserverRuntime` with `ObserverBinding` policies implementing `ObserverPolicy`, plus named `Projection` allowlists. | Empty runtime: no observers, notifications or holds. No detector/oracle is installed automatically. |
| Message delivery | Emit framework delivery envelopes with permitted recipients, availability times and stream keys. | The delivery state starts empty. No domain news, feeds or communications are synthesized. Existing generic delivery/hold mechanics remain available. |
| Scheduler | Supply a fresh object implementing `SchedulerProtocol`, or subclass `Scheduler`. | Deterministic heap scheduler ordered by `(due_time_us, phase, sequence)`; see the next section. |
| Pack artifacts | Implement `ArtifactExporter.artifacts(engine)` and register it via `registry.scenario(..., artifacts=...)`. | No extra files. Runner recordings still contain the standard manifest, resolved config, journals, events, result, metrics and `summary.md`. |
| Paired arms | Override `ScenarioPlugin.arms(config)` with `ArmSpec` objects. | `experiment` fails clearly before creating its output directory; no toy/control arms are assumed. |
| Experiment report | Override `report(path, manifest)`. | `report` fails as unsupported; it does not assume any other pack's metrics. |
| Named analyses | Override `analyze(name, config, output, execute)` and call the supplied `RunExecutor` for recorded sub-runs. | `analyze` fails clearly for unsupported names. The old `sensitivity` command is a compatibility alias for the analysis named `sensitivity`. |
| Extra source/resources | Override `source_roots()` and include `super().source_roots()` plus extra files or Python package roots. | Replay fingerprints all `.py` files under the plugin's top-level package, plugin class, entry point and provider distribution version. Non-Python resources and separately packaged dependencies require explicit inclusion and pinned application dependencies. |
| Commit sink | Supply an object implementing `CommitSink` when embedding the engine directly. | A bare `Engine` keeps commits in memory and writes no files. `run_config`/CLI attaches `RunRecorder`; custom sinks are unnecessary for normal packs. |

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

From Quorum, run `uv run --locked pytest -q tests/core/test_extensions.py` for the reference contract tests. Quorum publishes a `py.typed` marker so downstream strict type checks can inspect its interfaces. Type-check your pack too (for example, `mypy --strict src/my_pack`). Add your own domain tests; passing the counter example says nothing about the correctness of a new market or other domain model. Run `uv run --locked ruff check .` and `uv run --locked mypy src` for framework changes. See [refactor evidence](framework-extension-refactor.md) and the [framework API](agent-api.md) for the implemented boundary and audit record.
