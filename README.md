# Quorum

Quorum lets you run experiments with interacting agents and see what happened and why. Compare teams, policies, and information-sharing rules; inspect decisions, messages, model calls, and results.

The workspace includes market simulations and cooperative scheduling and coding examples. These screenshots show the market scenario:

![Run overview with outcomes and event filters](docs/images/workspace-outcomes.png)
![Recorded metrics over time](docs/images/workspace-charts.png)

## Minimal example

From an installed checkout, run the deterministic scheduling example:

```sh
uv run quorum run --config configs/cooperative-scheduling.yaml --output runs/scheduling-demo
```

Open `runs/scheduling-demo/scheduling.html` to inspect the schedules and evaluations. Use a new output directory for each run. No model API key is needed for this example.

## How it fits together

```text
Framework                    Execution, storage, replay, and shared UI
  └─ Scenario pack           Rules and behavior, such as cooperation
       └─ Task extension     Domain logic, such as scheduling or coding
            └─ Experiment   The question and comparisons to investigate
                 └─ Arm     One condition, such as a team with a critic
                      └─ Run  One execution on a task instance and seed
```

The cooperative pack handles assignments, submissions, reviews, revisions, and shared analysis. Task extensions supply their own inputs, evaluators, metrics, artifacts, and specialized UI.

A task extension and its reusable pack are composed into one scenario plugin, such as `cooperative_scheduling`. Packs can also run directly without a separate task extension. Agents, evaluators, and viewers are pluggable components, not extra levels.

## Guides

- [Using the workspace](docs/ui-usage.md)
- [Cooperative examples](docs/cooperative-extensions.md)
- [Extension interfaces and contracts](docs/specs/contracts/cooperative-extensions.md)
- [Setup and other documentation](docs/README.md)
