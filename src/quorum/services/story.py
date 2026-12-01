"""Read-only composition of optional scenario presentation capabilities."""
import math
from typing import Any

from pydantic import Field

from quorum.core.models import parse_json
from quorum.services.explorer import ExplorerService
from quorum.services.presentation import presentation_for
from quorum.services.read_session import read_snapshot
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
        selected = {d.key: [m for m in rows if m["metric_key"] == d.key] for d in presentation.metrics}
        ids = list({m["definition_id"] for matches in selected.values() for m in matches})
        definitions = {}
        size = self.explorer.context["limits"]["max_page_size"]
        for i in range(0, len(ids), size):
            definitions.update((d["id"], d) for d in self.store.get_metric_definitions(ids[i:i+size]))
        result = []
        for description in presentation.metrics:
            matches = selected[description.key]
            metric = matches[0] if len(matches) == 1 else None
            value = metric["value_json"] if metric else None
            definition = definitions.get(metric["definition_id"], {}) if metric else {}
            valid = (metric is not None and not metric["missing_reason"] and run["status"] == "completed"
                     and not run.get("recording_pending") and type(value) in (int, float)
                     and definition.get("namespace") == scenario and definition.get("name") == description.key
                     and definition.get("version") == description.metric_version
                     and all(metric[key] == getattr(description, key) for key in ("scope_json", "parameters_json", "horizon_json")))
            try:
                valid = valid and math.isfinite(value)
            except OverflowError:
                valid = False
            result.append({**description.model_dump(), **(plugin.outcome_display(run["config_json"], description.units) if hasattr(plugin, "outcome_display") else {}), "value": value if valid else None,
                "reason": None if valid else unavailable.get(description.key, "A complete, uniquely recorded metric with a compatible definition is unavailable."),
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
            run["elapsed_seconds"] = None
            page = self.store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run["id"],
                view=request.view, filters={"logical_name": "timing.json"}, limit=1))
            if page.items:
                try:
                    timing = parse_json(self.store.read_view_artifact(page.items[0]["id"], request.view).decode())
                    elapsed = timing.get("total_seconds") if isinstance(timing, dict) else None
                    if isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool) and math.isfinite(elapsed) and elapsed >= 0:
                        run["elapsed_seconds"] = elapsed
                except (ValueError, UnicodeError):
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
        else:
            data["presentation"] = None
        data["runs"] = runs
        self.store.get_view_runs(request.view)
        return {"data": data, "meta": self.explorer.metadata(request.view)}
