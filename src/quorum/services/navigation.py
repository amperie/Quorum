"""Lightweight hierarchy and plain-text descriptions, without reading evidence."""
from typing import Any

from quorum.services.presentation import outcome_metrics, presentation_for
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import Conflict, InvalidQuery
from quorum.storage.queries import DiscoveryQuery


def experiment_description(experiment: dict[str, Any]) -> str:
    config = experiment.get("config_json", {})
    base = config.get("base_config", {})
    _, presentation = presentation_for(experiment, [])
    return (experiment.get("metadata_json", {}).get("description") or config.get("description")
            or (base.get("description") if isinstance(base, dict) else "")
            or (presentation.question if presentation else "No description recorded."))


def arm_descriptions(experiment: dict[str, Any], keys: list[str]) -> list[dict[str, str]]:
    _, presentation = presentation_for(experiment, [])
    conditions = {c.key: c for c in presentation.conditions} if presentation else {}
    configured = {a["arm_id"]: a for a in experiment.get("config_json", {}).get("arms", [])
                  if isinstance(a, dict) and "arm_id" in a}
    planned = [r["arm"] for r in experiment.get("config_json", {}).get("runs", [])
               if isinstance(r, dict) and isinstance(r.get("arm"), str)]
    return [{"key": key, "label": configured.get(key, {}).get("label")
             or (conditions[key].label if key in conditions else key),
             "description": configured.get(key, {}).get("description")
             or (conditions[key].description if key in conditions else "No arm description recorded.")}
            for key in dict.fromkeys([*configured, *planned, *keys])]


def run_description(run: dict[str, Any]) -> str:
    return (run.get("metadata_json", {}).get("description")
            or run.get("config_json", {}).get("description") or "No run description recorded.")


def metric_unavailability(run: dict[str, Any], experiment: dict[str, Any] | None = None) -> dict[str, str]:
    plugin, _ = presentation_for(experiment if experiment is not None else run, [])
    return plugin.metric_unavailability(run["config_json"]) if plugin else {}


def headline(run):
    plugin, presentation = presentation_for(run, [])
    return next((m.model_dump() for m in outcome_metrics(plugin, presentation, run.get("config_json", {})) if m.key == presentation.headline_metric), None) if presentation else None


def headline_keys():
    from importlib.metadata import entry_points

    from quorum.core.extensions import load_plugin
    keys = []
    for entry in entry_points(group="quorum.scenarios"):
        presentation = load_plugin(entry.name).presentation()
        if presentation and presentation.headline_metric:
            keys.append(presentation.headline_metric)
    return sorted(set(keys))


@read_snapshot
def hierarchy(explorer: Any, experiment_id: str) -> dict[str, Any]:
    store = explorer.storage
    before = explorer.metadata()
    experiment = store.get_experiment(experiment_id)
    runs = []
    query = DiscoveryQuery(filters={"experiment_id": experiment_id}, metric_keys=explorer.headline_metric_keys,
                           limit=min(100, explorer.context["limits"]["max_page_size"]))
    while True:
        page = store.discover(query)
        runs.extend(page.items)
        if len(runs) > 1000:
            raise InvalidQuery("Hierarchy is limited to 1000 runs; use All runs and filters")
        if not page.next_cursor:
            break
        query.cursor = page.next_cursor
    arms = arm_descriptions(experiment, [r["arm"] for r in runs])
    episodes = {id: store.get_episode(id) for id in {r["episode_id"] for r in runs}}
    rows = [{key: r[key] for key in ("id", "name", "arm", "status", "episode_id", "continuation_seed",
                                    "scenario", "last_commit_seq", "summary_metrics")}
            | {"description": run_description(r), "headline_metric": headline(r), "metric_unavailability": metric_unavailability(r),
               "episode_key": episodes[r["episode_id"]]["episode_key"]}
            for r in runs]
    if explorer.metadata() != before:
        raise Conflict("Experiment changed; refresh navigation")
    return {"data": {"experiment": {"id": experiment_id, "name": experiment["name"],
                    "description": experiment_description(experiment)}, "arms": arms, "runs": rows},
            "meta": before}
