"""Recorded metric overlays across an experiment; no simulation or aggregation."""
import json
import math
from typing import Any

from quorum.core.research_presentation import ViewDefinition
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
    def read(self, experiment_id: str, metric_key: str | None = None, points: int = 200,
             run_id: str | None = None, revision: int | None = None, summary: bool = False) -> dict[str, Any]:
        expected_revision = revision
        revision = self.store.get_public_context()["revision"]
        if expected_revision is not None and expected_revision != revision:
            raise Conflict("Experiment changed while loading charts; refresh")
        if metric_key is not None and (points < 2 or points > self.explorer.context["limits"]["max_points"]):
            raise InvalidQuery("Invalid chart point budget")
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
        catalog, series, preferred = {}, [], []
        run_ids = [r["id"] for r in runs]
        if run_id is not None:
            if run_id not in run_ids or metric_key is None:
                raise InvalidQuery("Select a metric and a run from this experiment")
            runs = [r for r in runs if r["id"] == run_id]
        for run in runs:
            view = self.explorer.capture(ViewRequest(run_ids=[run["id"]]))
            metrics = inspector.rows("metrics", run["id"], view)
            plugin, _ = inspector.pack_series(run["id"], view)
            presentation = plugin.presentation() if plugin else None
            aliases = presentation.metric_series if presentation else {}
            if metric_key is None:
                primary = presentation.headline_metric if presentation else None
                try:
                    native = getattr(plugin, "research_view", lambda _: None)(run["config_json"]) if plugin else None
                    if native:
                        candidate = ViewDefinition.model_validate(native)
                        if presentation and candidate.primary_metric in {m.key for m in presentation.metrics}:
                            primary = candidate.primary_metric
                except (ValueError, TypeError, KeyError, AttributeError):
                    pass
                if primary and primary not in preferred:
                    preferred.append(primary)
                labels = {m.key: m.label for m in presentation.metrics} if presentation else {}
                summary_keys = {series: summary for summary, series in aliases.items()}
                for item in inspector.descriptors(run["id"], view)["data"]["series"]:
                    key = summary_keys.get(item["key"], item["key"])
                    catalog[key] = {"key": key, "label": labels.get(key, item.get("label", key)), "summary": False}
                for metric in metrics:
                    if type(metric["value_json"]) in (int, float) or metric["missing_reason"]:
                        key = metric["metric_key"]
                        catalog.setdefault(key, {"key": key, "label": labels.get(key, key), "summary": key not in aliases})
                continue
            series_key = aliases.get(metric_key, metric_key)
            use_summary = summary and metric_key not in aliases
            data: dict[str, Any] = ({"availability": "unavailable", "points": [], "reason": "No unique numeric summary"}
                    if use_summary else inspector.series(run["id"], view, series_key, points=points)["data"])
            matches = [m for m in metrics if m["metric_key"] == metric_key]
            if data["availability"] != "available" and metric_key not in aliases and len(matches) == 1 and not (summary and matches[0]["series_artifact_id"]):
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
                           "arm": run["arm"], "status": run["status"], "group": digest(signature),
                           "horizon": str(run["horizon"]), "decision_axis": inspector.decision_axis(run["id"], view), **data})
        execution = None
        pending_runs = []
        for artifact in self.store.list_artifacts(Owner(kind="experiment", id=experiment_id)) if run_id is None else []:
            if artifact.logical_name.startswith('run-preview.') and artifact.logical_name[12:-5] not in run_ids:
                preview = json.loads(self.store.read_artifact(artifact.id))
                if preview['run_id'] not in run_ids:
                    pending_runs.append(preview)
            if artifact.logical_name == "experiment.final.json":
                manifest = json.loads(self.store.read_artifact(artifact.id))
                execution = {"status": manifest["status"], "runs": manifest["runs"]}
        if self.store.get_public_context()["revision"] != revision:
            raise Conflict("Experiment changed while loading charts; refresh")
        return {"data": {"metrics": sorted(catalog.values(), key=lambda m: (preferred.index(m["key"]) if m["key"] in preferred else len(preferred), m["key"])),
                         "series": series, "run_count": len(run_ids), "run_ids": run_ids, "revision": revision, "execution": execution,
                         "pending_runs": pending_runs},
                "meta": self.explorer.metadata()}
