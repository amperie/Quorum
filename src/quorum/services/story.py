"""Read-only composition of optional scenario presentation capabilities."""
import math
from typing import Any

from pydantic import Field

from quorum.core.models import parse_json
from quorum.services.explorer import ExplorerService
from quorum.services.presentation import outcome_metrics, presentation_for
from quorum.services.read_session import read_snapshot
from quorum.services.research_presentation import research_view
from quorum.storage.errors import InvalidQuery, NotFound
from quorum.storage.models import Model
from quorum.storage.queries import EvidenceQuery, LineageQuery, ReadView


class StoryRequest(Model):
    run_ids: list[str] = Field(min_length=1, max_length=20)
    view: ReadView


class StoryService:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage

    def metric_outcomes(self, run, presentation, view, scenario, plugin=None):
        from quorum.services.navigation import metric_unavailability
        unavailable = metric_unavailability(run, self.store.get_experiment(run["experiment_id"]))
        rows, cursor = [], None
        while True:
            page = self.store.query_evidence(EvidenceQuery(kind="metrics", run_id=run["id"], view=view,
                limit=min(1000, self.explorer.context["limits"]["max_page_size"]), cursor=cursor))
            rows.extend(page.items)
            cursor = page.next_cursor
            if not cursor:
                break
        descriptions = outcome_metrics(plugin, presentation, run["config_json"])
        selected = {d.key: [m for m in rows if m["metric_key"] == d.key] for d in descriptions}
        ids = list({m["definition_id"] for matches in selected.values() for m in matches})
        definitions = {}
        size = self.explorer.context["limits"]["max_page_size"]
        for i in range(0, len(ids), size):
            definitions.update((d["id"], d) for d in self.store.get_metric_definitions(ids[i:i+size]))
        result = []
        for description in descriptions:
            matches = selected[description.key]
            metric = matches[0] if len(matches) == 1 else None
            value = metric["value_json"] if metric else None
            definition = definitions.get(metric["definition_id"], {}) if metric else {}
            reason = None
            if run.get("recording_pending"):
                reason = "Recorded results are still being ingested. Refresh after ingestion finishes."
            elif run["status"] != "completed":
                reason = f"Run is {run['status']}; a completed run is required for final outcomes."
            elif not matches:
                reason = unavailable.get(description.key, "No final measurement was recorded for this metric.")
            elif len(matches) != 1:
                reason = f"Found {len(matches)} measurements for this metric; a unique final result is required."
            elif not definition:
                reason = "The recorded metric definition is missing."
            elif definition.get("namespace") != scenario or definition.get("name") != description.key:
                reason = "The recorded metric definition identifies a different scenario or metric."
            elif definition.get("version") != description.metric_version:
                reason = f"Recorded metric version {definition.get('version')} is incompatible with expected version {description.metric_version}."
            elif any(metric[key] != getattr(description, key) for key in ("scope_json", "parameters_json", "horizon_json")):
                reason = "The recorded metric scope, parameters or horizon differ from this summary's definition."
            elif metric["missing_reason"]:
                reason = metric["missing_reason"]
            elif type(value) is bool and description.units == "boolean":
                value = int(value)
            elif type(value) not in (int, float):
                reason = "The recorded metric has no numeric value."
            else:
                try:
                    finite = math.isfinite(value)
                except OverflowError:
                    finite = False
                if not finite:
                    reason = "The recorded metric value is not finite."
            result.append({**description.model_dump(), **(plugin.outcome_display(run["config_json"], description.units) if hasattr(plugin, "outcome_display") else {}),
                "value": value if reason is None else None, "reason": reason,
                "metric_id": metric["id"] if metric else None})
        return result

    @read_snapshot
    def summary(self, request: StoryRequest):
        if len(set(request.run_ids)) != len(request.run_ids):
            raise InvalidQuery("Duplicate selected runs")
        indexed = {run["id"]: run for run in self.store.get_view_runs(request.view)}
        if any(id not in indexed for id in request.run_ids):
            raise NotFound("Run is outside the read view")
        runs = [dict(indexed[id]) for id in request.run_ids]
        for run in runs:
            run["analysis_coverage"] = self.store.analysis_publication(run["id"])
        for run in runs:
            run["elapsed_seconds"] = None
            page = self.store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run["id"],
                view=request.view, filters={"logical_name": "timing.json"}, limit=1))
            if page.items:
                try:
                    timing = parse_json(self.store.read_view_artifact(page.items[0]["id"], request.view).decode())
                    elapsed = timing.get("total_seconds") if isinstance(timing, dict) else None
                    if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) and math.isfinite(elapsed) and elapsed >= 0:
                        run["elapsed_seconds"] = elapsed
                except (ValueError, UnicodeError, InvalidQuery):
                    pass
        if len({r["experiment_id"] for r in runs}) != 1:
            raise InvalidQuery("Select runs from one experiment")
        experiment = self.store.get_experiment(runs[0]["experiment_id"])
        plugin, presentation = presentation_for(experiment, runs)
        data: dict[str, Any] = {"supported": False, "title": "Recorded experiment",
                "reason": "This scenario/version has no compatible automatic comparison. Explore its recorded runs and events."}
        if presentation is not None and plugin is not None:
            records = []
            if presentation.summary_artifact:
                for run in runs:
                    parents = self.store.query_lineage(LineageQuery(run_id=run["id"], view=request.view, depth=1, limit=1))
                    page = self.store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run["id"], view=request.view,
                        filters={"logical_name": presentation.summary_artifact}, limit=1))
                    artifact = page.items[0] if page.items else None
                    metric = parse_json(self.store.read_view_artifact(artifact["id"], request.view).decode()) if artifact else None
                    records.append({"run": {**run, "_has_parent": bool(parents.items)}, "metrics": metric,
                                    "artifact_id": artifact["id"] if artifact else None})
            explained = plugin.explain(records) if records else None
            if explained is not None:
                data = explained
            data["presentation"] = presentation.model_dump(mode="json")
            data["title"] = presentation.title
            data["question"] = presentation.question
            if presentation.metrics:
                data.setdefault("outcomes", {}).update((run["id"], self.metric_outcomes(run, presentation, request.view, experiment["scenario"], plugin)) for run in runs)
            data["research_views"] = {}
            for run in runs:
                semantic = research_view(plugin, presentation, run, experiment["scenario_version"],
                    data.get("outcomes", {}).get(run["id"], []), request.view.revision)
                if semantic is not None:
                    data["research_views"][run["id"]] = semantic.model_dump(mode="json")
        else:
            data["presentation"] = None
        data["runs"] = runs
        self.store.get_view_runs(request.view)
        return {"data": data, "meta": self.explorer.metadata(request.view)}
