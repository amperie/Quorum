"""Resolve compatible optional presentation without importing a domain pack."""
from typing import Any

from quorum.core.extensions import ScenarioPlugin, load_plugin
from quorum.core.presentation import ScenarioPresentation


def presentation_for(experiment: dict[str, Any], runs: list[dict[str, Any]]) -> tuple[ScenarioPlugin | None, ScenarioPresentation | None]:
    try:
        plugin = load_plugin(experiment["scenario"])
    except ValueError:
        return None, None
    description = plugin.presentation()
    if (description is None or experiment["scenario_version"] not in description.scenario_versions
            or any(r.get("config_json", {}).get("scenario") != experiment["scenario"] for r in runs)):
        return None, None
    return plugin, description
