# Quorum

**Run experiments with interacting agents, control what they can know, and inspect what actually happened.**

Quorum is a simulation and experiment workspace for studying agent behavior. Put scripted agents, language-model agents, or a mixture of both into an environment; change their rules or information; then compare outcomes and follow the evidence back to individual decisions.

Use it to ask questions such as: Does delayed information change decisions? Does a different agent policy improve outcomes? What happens when a message is shared with one group but withheld from another?

## One framework, swappable scenario packs

A **scenario pack** defines the world of an experiment: its participants, available actions, rules, information, and measures of success. It also supplies the labels, metric definitions, summaries and chart choices that make its results understandable. Quorum supplies the shared machinery for running, recording, comparing and inspecting those experiments.

Changing the pack changes the domain. You keep the same experiment workflow and explorer rather than building a separate application for every simulation.

| Included pack | What you can explore |
|---|---|
| **Toy transfer** | A small example for learning how agents, messages and recorded outcomes fit together. |
| **Synthetic market** | Orders, trades, agent accounts and market outcomes; private-value configurations also measure gains from trade and allocative efficiency. |
| **E1 information/intervention experiment** | Market behavior under different information and intervention conditions, with named baselines and comparisons. |

Packs are extensible software, not just saved settings. An existing pack can offer many scenarios through configuration; a new kind of world or new rules require pack implementation. The [standalone counter example](examples/counter-pack/) shows how a separately installed pack connects to Quorum.

## Concepts that matter

**Agents and policies.** An agent is a participant; its policy determines how it chooses actions. A policy can follow a script or consult a language model, where the pack supports it. Names, descriptions and metadata explain each participant's role. The explorer can show recorded agent configuration alongside activity.

**Information spaces.** These define who can publish information, who can read it, and when it becomes available. Think of a public news feed, a private inbox, or a shared team channel. Routes can delay delivery or remove selected fields. One group might receive a complete update immediately while another receives a delayed, reduced version. Quorum records source and delivery history so you can distinguish what existed in the world from what an agent actually saw. Information spaces are an optional capability that a pack must integrate.

**Runs, conditions and experiments.** A run is one execution with a particular configuration and random seed. A condition, also called an *arm*, represents a variation such as a different policy or information delay. An experiment organizes runs across conditions and repetitions. Simulation time is time inside the modeled world, not the time the computer takes to execute it.

**Observations, decisions and outcomes.** What an agent received, what it proposed, and what the environment accepted are distinct records. In a market, submitting an order does not mean a trade occurred. Inspect those steps separately when explaining behavior.

**Recording, replay and branching.** Quorum preserves configuration, events, state and model evidence. Compatible recordings can be replayed using saved model responses, without new provider calls. Exact replay requires matching code and runtime. [Run branching](docs/run-branching.md) reconstructs decision-boundary checkpoints by verified replay, then executes independent continuations with explicit interventions, matched seeds and multi-run comparisons.

## How it fits together

![PNG architecture diagram showing configuration and scenario packs feeding the simulation engine, optional model providers, recording, storage, replay and the browser explorer.](docs/images/architecture.png)

The pack defines the meaning of the experiment. The engine applies its rules and records the evidence. The explorer reads those records using the pack's presentation definitions. Storage can be local files or PostgreSQL with MinIO for artifacts.

## Build and manage the UI

The browser workspace uses React, TypeScript and Vite. FastAPI serves compiled
assets; running Quorum does **not** require a separate Node server. Compiled
assets are included in the repository and Python package.

Frontend development requires Node.js 22.12+ and npm. From a source checkout:

```shell
uv sync --extra web
uv run quorum ui install       # locked dependencies, typecheck, production build
uv run quorum ui build         # rebuild after frontend source changes
uv run quorum ui check         # TypeScript, lint and frontend unit tests
uv run quorum ui start         # serve compiled UI using deployment YAML/.env
uv run quorum ui status
uv run quorum ui stop
```

`./setup.sh` also installs and compiles the frontend. On Windows the same commands
work, or use `.venv/Scripts/python.exe -m quorum ui install`. No global npm
packages are installed. `quorum ui install --root PATH` builds a specified source
checkout. See `quorum ui --help` and `quorum ui build --help`.

For live frontend development, run `quorum ui serve` in one terminal and
`quorum ui dev` in another. The Vite proxy expects the API at port **8765**;
adjust `frontend/vite.config.ts` if your deployment uses another port. Authenticate
through the Vite URL. Production builds stay under `src/quorum/web/static/dist`.
Commit rebuilt assets with frontend changes so source installs and wheels work
without a JavaScript toolchain. Dependency changes require updating
`frontend/package-lock.json` and rerunning `quorum ui install`.

For a quick browser acceptance pass, install Chromium with
`uv run playwright install chromium`, then run
`uv run pytest tests/test_workspace_browser.py -k file -q`.
This uses disposable local data and covers navigation, filtering, comparisons,
mobile layout, and recovery. See [the design and validation record](docs/ui-redesign.md)
for the migration's parity audit.

The workspace starts with **Experiments**. Each experiment has **Results**,
**Runs**, and **Conditions**. Results separates all-run summaries from one
repetition; Conditions explains arms and provides the repetition matrix. Runs
has one searchable, groupable table. Opening a run or comparison replaces the
workspace instead of adding another table below it. Run filters persist across
analysis tabs; chart series retain their declared scope, and technical evidence
is not recomputed by activity filters.

## Start with an example

Follow the [setup guide](docs/linux-setup.md) for a Linux deployment, or the [configuration guide](docs/config-reference.md) and [storage guide](docs/storage-usage.md) for an existing installation. Start with a scripted example to learn the workflow without model-provider calls.

From an installed checkout:

```bash
# One small run
uv run q configs/toy.yaml

# Compare conditions in a small experiment
uv run q configs/toy_experiment.yaml

# Run the ten-run market experiment with ten local Ray workers
uv run --locked --no-dev q configs/market/market_scale_10x100_experiment.yaml --ray-workers 10

# Explore private values and market efficiency
uv run q configs/market/market_allocative_efficiency.yaml
```

`q CONFIG.yaml` is equivalent when the command is on your path. Add `--live` for the terminal progress dashboard. Runs use `data/deployment.yaml` when present, otherwise `config.yaml`.
Use `q -h`, `q --help`, or `q` alone for detailed usage. Ray is included in the
standard dependencies; `--ray-workers N` selects local Ray without changing YAML.

Open the explorer connected to the same store. For a local configuration, the [UI guide](docs/ui-usage.md) covers dependencies, starting it and signing in:

```bash
uv run python -m quorum ui init-token --config config.yaml
uv run python -m quorum ui start --config config.yaml
```

Use your deployment configuration instead of `config.yaml` when applicable. The command prints the browser URL; the access token is stored in the configured secrets file. Browsing recorded results does not rerun simulations or call a model.

## Explore a run

Start with **Overview** for outcomes and participants. Use **Timeline & decisions** to follow activity, **Charts** to inspect measurements over time, and **Technical evidence** for configuration, raw records and downloadable artifacts. A pack can also name a focused outcomes tab, such as **Executed trades**.

These are cropped captures of the explorer using example and test runs. Their values illustrate the interface, not a claim about agent performance.

**Focus on a time window.** The selected range is explicit. Use event-count bubbles, participant and information-space filters to narrow activity; select a histogram interval to zoom in, then return to the full run or previous range.

![Time controls showing a 60–70 second window within a 100-second run, participant filters and event-count bubbles.](docs/images/explorer-filters.png)

**Inspect a measurement.** Charts show recorded points with the pack's units and definitions. Hover or focus a point for details; select it to inspect its time.

![Cumulative allocative-efficiency chart with its definition, percentage axis and simulation timestamps.](docs/images/explorer-chart.png)

**Read an outcome.** Event details translate records into domain terms while keeping the underlying technical evidence accessible.

![Trade detail showing buyer, seller, asset, quantity, price, fees and total payment.](docs/images/explorer-trade.png)

**Compare conditions.** Experiment summaries explain differences against named baselines and identify the scope of the comparison.

![Result cards comparing a rumor condition, a clean baseline and a detector intervention for one paired seed.](docs/images/explorer-comparison.png)

## How to interpret results

1. **Check completion and coverage.** A completed run finished executing; that alone does not make every measurement valid. Check missing values, excluded runs and how many repetitions support a comparison. Missing is not zero.
2. **Read the definition and scope.** Check units, measurement window and denominator. Whole-run totals, cumulative curves and interval measurements answer different questions. Final metrics can include events after the last regularly sampled chart point.
3. **Distinguish navigation from recalculation.** Charts follow the shared time window. Event filters narrow activity but do not recompute every metric for that subset. Use a pack-provided participant series for participant-level measurements. Summary outcomes and technical files retain their recorded scope.
4. **Trace surprising results.** Find the event, preceding decision and recorded agent observations, then consult raw evidence if needed. An agent's description explains its intended role; its trace shows what it did.
5. **Compare like with like.** Check configurations and measurement definitions, use appropriate baselines, and repeat across seeds. A difference between two runs is descriptive evidence; it does not establish a causal effect by itself.

For example, the market pack's **cumulative allocative efficiency** compares realized gains with all achievable gains. **Efficiency at executed volume** asks how well the market allocated the quantity that actually traded; it excludes the penalty for profitable volume left untraded. **Surplus per trading cycle** shows when gains were captured. These are complementary views, not interchangeable scores. See [market metric definitions](docs/market-efficiency.md).

## Design your own scenario

Begin with the question you want to answer. Then specify these choices; available settings depend on the pack you choose or build.

| Design choice | Options to consider |
|---|---|
| **World and resources** | Initial conditions, resources, capacities and constraints that must always hold. |
| **Participants** | Agent count, roles, objectives, policies or models, starting resources, descriptions and metadata. |
| **Actions and rules** | Allowed proposals, acceptance and rejection rules, conflict resolution and consequences. |
| **Information access** | Public, private and group access; publishing permissions; routes, delays and removed fields. |
| **Time and external events** | Decision frequency, action delays, scheduled changes or shocks, and stopping conditions. |
| **Conditions and interventions** | What changes between conditions, the baseline, and any supported message or environment interventions. |
| **Observers** | What monitors may see, what they detect or record, and any explicitly permitted interventions. |
| **Measurements** | Success and failure definitions, units, denominators, measurement windows, missingness and comparison rules. |
| **Repetitions and budgets** | Seeds, conditions, event limits and limits on model calls, tokens and concurrency. |
| **Presentation and evidence** | Headline outcomes, charts, event categories, agent groups, explanations and exports. |

If only settings change, start from an existing configuration. If only decision behavior changes, add or adapt a policy within the pack. If the world, legal actions or transition rules change, create a new pack. An experiment can also wrap an existing pack to add conditions and analysis, as E1 does with the market.

Creating a new pack requires implementation; the explorer is not a visual scenario builder. Write a short specification covering the choices above, then use the [pack-authoring guide](docs/creating-a-pack.md) and [UI presentation contract](docs/scenario-presentation.md) to implement it. Domain rules, metric meanings and visualization choices belong in the pack.

## Learn more

- [First market simulation](docs/first-market-simulation.md): a guided domain example.
- [Explorer guide](docs/ui-usage.md): navigation, inspection and server setup.
- [Information spaces](docs/information-spaces.md): visibility and delivery examples.
- [Configuration reference](docs/config-reference.md): supported settings and commands.
- [Documentation index](docs/README.md): implementation status and further reading.
- [Tests and acceptance](docs/end-to-end-tests.md): verification coverage and remaining acceptance work.
- [Workspace instructions](AGENTS.md): guidance for contributors.
