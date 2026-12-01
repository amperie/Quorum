"""Recorded metric overlays across an experiment; no simulation or aggregation."""
import json
import math
from typing import Any

from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import Conflict, InvalidQuery
from quorum.storage.models import Owner, digest
from quorum.storage.queries import DiscoveryQuery, ViewRequest


class ExperimentCharts:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage

    @read_snapshot
    def read(self, experiment_id: str, metric_key: str | None = None, points: int = 200) -> dict[str, Any]:
        revision = self.store.get_public_context()["revision"]
        self.store.get_experiment(experiment_id)
        query = DiscoveryQuery(filters={"experiment_id": experiment_id}, limit=100)
        runs = []
        while True:
            page = self.store.discover(query)
            runs.extend(page.items)
            if len(runs) > 100:
                raise InvalidQuery("Experiment charts support up to 100 runs")
            if not page.next_cursor:
                break
            query.cursor = page.next_cursor
        inspector = InspectionService(self.explorer)
        catalog, series = {}, []
        for run in runs:
            view = self.explorer.capture(ViewRequest(run_ids=[run["id"]]))
            metrics = inspector.rows("metrics", run["id"], view)
            if metric_key is None:
                for item in inspector.descriptors(run["id"], view)["data"]["series"]:
                    catalog[item["key"]] = {"key": item["key"], "label": item.get("label", item["key"])}
                for metric in metrics:
                    if type(metric["value_json"]) in (int, float) or metric["missing_reason"]:
                        key = metric["metric_key"]
                        catalog.setdefault(key, {"key": key, "label": key})
                continue
            data = inspector.series(run["id"], view, metric_key, points=points)["data"]
            matches = [m for m in metrics if m["metric_key"] == metric_key]
            if data["availability"] != "available" and len(matches) == 1:
                metric = matches[0]
                value = metric["value_json"]
                if type(value) in (int, float) and math.isfinite(value) and not metric["missing_reason"]:
                    data = {"availability": "available", "points": [{"time_us": run["horizon"], "value": value}],
                            "definition": self.store.get_metric_definitions([metric["definition_id"]])[0],
                            "method": "final-summary", "returned_count": 1, "original_count": 1}
                else:
                    data["reason"] = metric["missing_reason"] or "Not a numeric metric"
            definition = data.get("definition", {})
            signature = {k: definition.get(k) for k in ("units", "version", "code_hash", "description", "display_divisor", "display_units")}
            scientific = {k: v for k, v in run["config_json"].items() if k not in {"run_id", "episode_id", "display_name", "description"}}
            scientific["engine"] = {k: v for k, v in scientific.get("engine", {}).items() if k != "seed"}
            signature["configuration"] = scientific
            signature["scenario"] = [run["scenario"], run["scenario_version"]]
            signature["horizon"] = run["horizon"]
            signature["models"] = run["models_json"]
            signature["runtime"] = {k: run["dependency_versions_json"].get(k) for k in ("python", "rng", "dependencies")}
            signature["kind"] = "summary" if data.get("method") == "final-summary" else "series"
            if len(matches) == 1:
                signature.update({k: matches[0][k] for k in ("parameters_json", "scope_json", "horizon_json")})
            series.append({"run_id": run["id"], "name": run["name"], "seed": run["continuation_seed"],
                           "arm": run["arm"], "status": run["status"], "group": digest(signature), **data})
        execution = None
        for artifact in self.store.list_artifacts(Owner(kind="experiment", id=experiment_id)):
            if artifact.logical_name == "experiment.final.json":
                manifest = json.loads(self.store.read_artifact(artifact.id))
                execution = {"status": manifest["status"], "runs": manifest["runs"]}
        if self.store.get_public_context()["revision"] != revision:
            raise Conflict("Experiment changed while loading charts; refresh")
        return {"data": {"metrics": sorted(catalog.values(), key=lambda m: m["key"]),
                         "series": series, "run_count": len(runs), "execution": execution},
                "meta": self.explorer.metadata()}
