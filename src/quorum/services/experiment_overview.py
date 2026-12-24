"""Descriptive arm summaries across seeds, with explicit missingness."""
from collections import Counter
from statistics import mean, median, stdev
from typing import Any

from quorum.services.explorer import ExplorerService
from quorum.services.story import StoryRequest, StoryService
from quorum.storage.errors import Conflict, InvalidQuery
from quorum.storage.models import digest
from quorum.storage.queries import DiscoveryQuery, ViewRequest


class ExperimentOverview:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage

    def summary(self, experiment_id: str) -> dict[str, Any]:
        revision = self.store.get_public_context()["revision"]
        self.store.get_experiment(experiment_id)
        runs = []
        query = DiscoveryQuery(filters={"experiment_id": experiment_id}, limit=min(100, self.explorer.context["limits"]["max_page_size"]))
        while True:
            page = self.store.discover(query)
            runs.extend(page.items)
            if len(runs) > 1000:
                raise InvalidQuery("Experiment summary is limited to 1000 runs")
            if not page.next_cursor:
                break
            query.cursor = page.next_cursor
        arms: dict[str, Any] = {}
        metrics: dict[str, Any] = {}
        headline_keys = set()
        preferred_metrics = set()
        seeds = {r["continuation_seed"] for r in runs}
        outcomes = {}
        question = None
        artifact_story = False
        native_headlines: set[str] = set()
        size = min(20, self.explorer.context["limits"]["max_selected_runs"])
        for start in range(0, len(runs), size):
            ids = [r["id"] for r in runs[start:start+size]]
            view = self.explorer.capture(ViewRequest(run_ids=ids, include_ancestors=False))
            result = StoryService(self.explorer).summary(StoryRequest(run_ids=ids, view=view))["data"]
            outcomes.update(result.get("outcomes", {}))
            presentation = result.get("presentation") or {}
            artifact_story = artifact_story or bool(presentation.get("summary_artifact"))
            native_views = result.get("research_views", {})
            for native in native_views.values():
                question = question or native["question"]
                native_headlines.update(section["model_ref"] for section in native["sections"] if section["priority"] == "primary")
            question = question or presentation.get("question")
            headline = presentation.get("headline_metric")
            if headline:
                headline_keys.add(headline)
        for run in runs:
            arm = arms.setdefault(run["arm"], {"arm": run["arm"], "runs": 0, "statuses": Counter(), "seeds": set(), "metrics": {}, "examples": []})
            arm["runs"] += 1
            arm["statuses"][run["status"]] += 1
            arm["seeds"].add(run["continuation_seed"])
            if len(arm["examples"]) < 3:
                arm["examples"].append({"id": run["id"], "name": run["name"], "status": run["status"]})
            for outcome in outcomes.get(run["id"], []):
                # Keep metrics with different definitions/scopes/horizons/provenance separate.
                key = digest({k: outcome.get(k) for k in ("key", "units", "metric_version", "scope_json", "parameters_json", "horizon_json", "description", "display_units", "display_divisor")}
                             | {"horizon": run["horizon"], "code": run["code_fingerprint"],
                                "runtime": run.get("dependency_versions_json"), "scenario_version": run.get("scenario_version"),
                                "models": run.get("models_json")})
                group = metrics.setdefault(key, {"key": key, "metric_key": outcome["key"], "label": outcome["label"],
                    "units": outcome["units"], "scope": outcome["scope"], "horizon_us": str(run["horizon"]),
                    "description": outcome.get("description"), "metric_version": outcome.get("metric_version"),
                    "display_units": outcome.get("display_units"), "display_divisor": outcome.get("display_divisor", 1), "arms": []})
                if run["arm"] not in group["arms"]:
                    group["arms"].append(run["arm"])
                if outcome["key"] in (native_headlines or headline_keys):
                    preferred_metrics.add(key)
                entries = arm["metrics"].setdefault(key, [])
                entries.append({"value": outcome["value"], "seed": run["continuation_seed"], "run_id": run["id"]})
        for arm in arms.values():
            arm["missing_seeds"] = len(seeds - arm["seeds"])
            arm["seeds"] = len(arm["seeds"])
            for key, entries in arm["metrics"].items():
                duplicates = Counter(e["seed"] for e in entries)
                valid = [e for e in entries if e["value"] is not None and duplicates[e["seed"]] == 1]
                values = [e["value"] for e in valid]
                center = median(values) if values else None
                arm["metrics"][key] = {"n": len(values), "missing_or_duplicate": arm["runs"]-len(values),
                    "mean": mean(values) if values else None, "median": center,
                    "min": min(values) if values else None, "max": max(values) if values else None,
                    "sd": stdev(values) if len(values) > 1 else None,
                    "representative": min(valid, key=lambda e: abs(e["value"]-center))["run_id"] if valid else None,
                    "lowest": min(valid, key=lambda e: e["value"])["run_id"] if valid else None,
                    "highest": max(valid, key=lambda e: e["value"])["run_id"] if valid else None,
                    "by_seed": {e["seed"]: e["value"] for e in valid}}
        pairs = []
        names = sorted(arms)
        for baseline, treatment in zip(names, names[1:]):
            for key in arms[baseline]["metrics"].keys() & arms[treatment]["metrics"].keys():
                a, b = arms[baseline]["metrics"][key]["by_seed"], arms[treatment]["metrics"][key]["by_seed"]
                common = sorted(a.keys() & b.keys())
                differences = [b[s]-a[s] for s in common]
                pairs.append({"baseline": baseline, "treatment": treatment, "metric": key, "n": len(common),
                    "mean_difference": mean(differences) if differences else None,
                    "min_difference": min(differences) if differences else None, "max_difference": max(differences) if differences else None})
        for arm in arms.values():
            for metric in arm["metrics"].values():
                metric.pop("by_seed")
        if self.store.get_public_context()["revision"] != revision:
            raise Conflict("Experiment changed while summarizing")
        default_metric = next((key for key in metrics if key in preferred_metrics), next(iter(metrics), None))
        return {"data": {"arms": list(arms.values()), "metrics": list(metrics.values()), "default_metric": default_metric, "question": question, "artifact_story": artifact_story, "runs": len(runs), "seeds": len(seeds), "pairs": pairs,
            "note": "Descriptive summaries, not causal estimates. Only compatible, completed metric values are included; duplicate seeds within an arm are excluded. SD is sample standard deviation, not uncertainty of the mean. Missing seeds are relative to the observed seed union; unscheduled or unrecorded runs cannot be inferred. Paired differences compare adjacent arm names using matching seeds; configuration equivalence is not asserted."}, "meta": self.explorer.metadata()}
