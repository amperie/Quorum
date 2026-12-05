# Quorum

**Build worlds for agents. Change the conditions. Follow the evidence.**

Quorum is a simulation and experiment workspace for studying how interacting agents behave. Combine scripted and language-model agents, control their rules and information, and compare what happens across repeated runs.

## What you can explore

- **Agent behavior:** compare policies, models, roles and objectives in the same environment.
- **Information flow:** vary who receives a message, when it arrives, and what it contains. Inspect what an agent actually saw before acting.
- **Market dynamics:** simulate orders, trades and participant accounts; study allocation, gains from trade and the effects of information or interventions.
- **Controlled comparisons:** organize baseline and alternative conditions, repeat across seeds, and compare outcomes alongside the underlying events.
- **Alternative continuations:** branch from a recorded decision boundary, change an intervention, and compare what follows. Replay compatible recordings using saved model responses.
- **New domains:** implement scenario packs with their own participants, actions, rules, metrics and visualizations while reusing the experiment and inspection tools.

Questions might include: Does delayed information change decisions? How do different policies respond to the same event? Which interventions change coordination or market outcomes? Where does an agent's intended behavior differ from its recorded actions?

## From experiments to evidence

An **experiment** groups a study. **Conditions**, also called *arms*, define the variations being compared. A **run** is one execution of a condition with a particular configuration and seed. Branches track alternative continuations of an execution.

The experiment workspace separates **Results**, **Runs** and **Conditions**. Compare outcomes across repetitions, overlay recorded metrics, or narrow the run list before inspecting a single execution.

Within a run, move between **Overview**, **Timeline & decisions**, **Charts**, pack-specific outcomes and **Technical evidence**. Filter by time, participant or event category; trace an outcome back to decisions, observations, model calls and recorded snapshots.

**Understand outcomes.** See traded volume, market efficiency, participant surplus and gains from trade, with definitions beside each measure.

![Market overview with event filters and outcome cards for volume, efficiency, buyer and seller surplus, and gains from trade.](docs/images/workspace-outcomes.png)

**Explore change over time.** Follow recorded measurements and select chart points to inspect their values and context.

![Charts showing allocative efficiency over time and surplus per trading cycle.](docs/images/workspace-charts.png)

**Inspect individual outcomes.** Narrow the time window and examine trades by buyer, seller, asset, quantity and price.

![Executed trades table beneath time controls, event-category filters and an activity histogram.](docs/images/workspace-trades.png)

**Trace the sequence.** Filter the timeline to relevant interactions and open recorded world snapshots to inspect available state.

![Timeline filtered to trades, with recorded world snapshot links and individual trade events.](docs/images/workspace-timeline.png)

These screenshots show a market simulation. Scenario packs supply the domain labels, outcomes and chart definitions. Missing measurements remain explicit, and recorded evidence stays available for inspection and download. A difference between runs is descriptive evidence, not proof of causality.

## Built to extend

The included examples cover toy transfers, synthetic markets, and information/intervention studies. Packs define the simulated world; Quorum provides execution, recording, comparison, replay and the browser workspace. The [standalone counter pack](examples/counter-pack/) demonstrates a separately installed domain extension.

The engine is written in Python. The UI uses React and TypeScript, served by FastAPI. Records can live in local files or PostgreSQL with MinIO for artifacts.

## Further reading

- [Explorer capabilities](docs/ui-usage.md)
- [Run branching and replay](docs/run-branching.md)
- [Market metrics and interpretation](docs/market-efficiency.md)
- [Deterministic cooperative scheduling](docs/cooperative.md)
- [Writing a scenario pack](docs/specs/contracts/creating-a-pack.md)
- [Information spaces](docs/specs/contracts/information-spaces.md)
- [Specifications](docs/specs/README.md) and [documentation index](docs/README.md)
