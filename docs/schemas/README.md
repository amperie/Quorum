# Generated configuration schemas

These JSON schemas describe current configuration models. They do not migrate
existing run records. Cross-field rules and installed pack validation still run
in Python; use `quorum validate --config PATH` before starting an experiment.

| File | Model | Applies to |
| --- | --- | --- |
| [run](run.schema.json) | `quorum.core.config.RunConfig` | Complete run configuration |
| [market](market.schema.json) | `quorum.packs.market.config.MarketConfig` | Market `scenario_params` |
| [E1](e1.schema.json) | `quorum.experiments.e1.config.E1Config` | E1 `scenario_params` |
| [experiment](experiment.schema.json) | `quorum.config_cli.ExperimentConfig` | Paired experiment configuration |
| [runtime](agent-runtime.schema.json) | `quorum.core.agent_runtime.AgentRuntimeConfig` | Per-agent `runtime_limits` |
| [market model agent](market-model-agent.schema.json) | `quorum.packs.market.agents.ModelOptions` | `actors[].params` for market `policy: model` |

Regenerate from the repository root with the locked Python environment:

```python
import json
from pathlib import Path
from quorum.config_cli import ExperimentConfig
from quorum.core.agent_runtime import AgentRuntimeConfig
from quorum.core.config import RunConfig
from quorum.experiments.e1.config import E1Config
from quorum.packs.market.agents import ModelOptions
from quorum.packs.market.config import MarketConfig

models = {
    "run": RunConfig, "market": MarketConfig, "e1": E1Config,
    "experiment": ExperimentConfig, "agent-runtime": AgentRuntimeConfig,
    "market-model-agent": ModelOptions,
}
for name, model in models.items():
    Path(f"docs/schemas/{name}.schema.json").write_text(
        json.dumps(model.model_json_schema(), indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
```

See [configuration usage](../config-reference.md) and [agent runtime](../agent-runtime.md)
for defaults, loops, model profiles, advertised space capabilities, and limits.
