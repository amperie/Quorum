"""Read-only application composition over the public storage boundary."""

from collections import OrderedDict
from threading import RLock
from typing import Any

from quorum.services.presentation import outcome_metrics, presentation_for
from quorum.services.read_session import read_snapshot
from quorum.storage.base import StorageBackend
from quorum.storage.errors import Conflict, NotFound
from quorum.storage.queries import (
    DiscoveryQuery,
    EvidenceQuery,
    LineageQuery,
    ReadView,
    ViewRequest,
)


class ExplorerService:
    def __init__(self, storage: StorageBackend, expected_store_id: str | None = None) -> None:
        self.storage = storage
        self.event_cache: OrderedDict[str, tuple[dict[str, Any], ...]] = OrderedDict()
        self.event_cache_lock = RLock()
        self.metric_cache: OrderedDict[str, tuple[dict[str, Any], int]] = OrderedDict()
        self.metric_cache_lock = RLock()
        self.context = storage.get_public_context()
        from quorum.services.navigation import headline_keys
        self.headline_metric_keys = headline_keys()
        if expected_store_id and self.context["store_id"] != expected_store_id:
            raise Conflict("Explorer is connected to a different store")

    def metadata(self, view: ReadView | None = None) -> dict[str, Any]:
        source = view.model_dump() if view is not None else self.storage.get_public_context()
        return {"api_version": "1", "store_id": source["store_id"], "revision": source["revision"],
                "read_view": view.model_dump() if view is not None else None}

    @read_snapshot
    def discover(self, query: DiscoveryQuery) -> dict[str, Any]:
        from quorum.services.navigation import (
            arm_descriptions,
            experiment_description,
            run_description,
        )
        before = self.storage.get_public_context()
        query = DiscoveryQuery.model_validate(query)
        if query.kind == "runs" and not query.metric_keys:
            query = query.model_copy(update={"metric_keys": self.headline_metric_keys})
        page = self.storage.discover(query)
        if query.kind == "runs":
            descriptions = {}
            experiments = {}
            arms = {}
            for row in page.items:
                if row["experiment_id"] not in experiments:
                    experiments[row["experiment_id"]] = self.storage.get_experiment(row["experiment_id"])
                experiment = experiments[row["experiment_id"]]
                arm_key = (row["experiment_id"], row["arm"])
                if arm_key not in arms:
                    arms[arm_key] = next(a for a in arm_descriptions(experiment, [row["arm"]]) if a["key"] == row["arm"])
                arm = arms[arm_key]
                row["arm_label"], row["arm_description"] = arm["label"], arm["description"]
                key = (row["scenario"], row["scenario_version"])
                if key not in descriptions:
                    descriptions[key] = presentation_for(row, [])
                plugin, description = descriptions[key]
                condition = next((c for c in description.conditions if c.key == row["arm"]), None) if description and row["config_json"].get("scenario") == row["scenario"] else None
                row["condition_label"] = condition.label if condition else row["name"] or "Unnamed run"
                row["condition_description"] = condition.description if condition else ""
                row["description"] = run_description(row)
                row["headline_metric"] = next((m.model_dump() for m in outcome_metrics(plugin, description, row["config_json"]) if m.key == description.headline_metric), None) if description else None
                row["metric_unavailability"] = plugin.metric_unavailability(row["config_json"]) if plugin else {}
                if query.compact:
                    engine = row["config_json"].get("engine") or {}
                    row["config_json"] = {"engine": {k: engine[k] for k in ("start_time_us", "end_time_us", "decision_interval_us") if k in engine}}
        elif query.kind == "experiments":
            for row in page.items:
                row["description"] = experiment_description(row)
        meta = self.metadata()
        if before["revision"] != meta["revision"]:
            raise Conflict("Discovery changed; refresh")
        return {"data": page.items, "meta": meta, "page": {"next_cursor": page.next_cursor, "has_more": page.next_cursor is not None}}

    def capture(self, request: ViewRequest) -> ReadView:
        return self.storage.capture_read_view(ViewRequest.model_validate(request))

    def public_context(self) -> dict[str, Any]:
        context = self.storage.get_public_context()
        return {"data": context, "meta": {"api_version": "1", "store_id": context["store_id"], "revision": context["revision"]}}

    def experiment(self, id: str) -> dict[str, Any]:
        before = self.metadata()
        data = self.storage.get_experiment(id)
        if self.metadata() != before:
            raise Conflict("Discovery changed; refresh")
        return {"data": data, "meta": before}

    def definitions(self, ids: list[str]) -> dict[str, Any]:
        return {"data": self.storage.get_metric_definitions(ids), "meta": self.metadata()}

    def run(self, id: str, view: ReadView | None = None) -> dict[str, Any]:
        view = ReadView.model_validate(view) if view is not None else self.capture(ViewRequest(run_ids=[id]))
        for row in self.storage.get_view_runs(view):
            if row["id"] == id:
                return {"data": {**row, "analysis_coverage": self.storage.analysis_publication(id)}, "meta": self.metadata(view)}
        raise NotFound("Run is outside the read view")

    def evidence(self, query: EvidenceQuery) -> dict[str, Any]:
        query = EvidenceQuery.model_validate(query)
        page = self.storage.query_evidence(query)
        return {"data": page.items, "meta": self.metadata(query.view),
                "page": {"next_cursor": page.next_cursor, "has_more": page.next_cursor is not None}}

    def lineage(self, query: LineageQuery) -> dict[str, Any]:
        query = LineageQuery.model_validate(query)
        page = self.storage.query_lineage(query)
        return {"data": page.items, "meta": {**self.metadata(query.view), "unexpanded_edges": page.high_water},
                "page": {"next_cursor": page.next_cursor, "has_more": page.next_cursor is not None}}

    def exact(self, kind: str, run_id: str, id: str, view: ReadView) -> dict[str, Any]:
        result = self.evidence(EvidenceQuery.model_validate(dict(kind=kind, run_id=run_id, view=view, filters={"id": id}, limit=1)))
        if not result["data"]:
            raise NotFound("Evidence not found in the selected run")
        result["data"] = result["data"][0]
        if kind == "events":
            from quorum.services.presentation import event_summary
            config = self.storage.get_run(run_id)["config_json"]
            result["data"] = dict(result["data"], presentation=event_summary(result["data"], config))
        result.pop("page")
        return result

    def download(self, artifact_id: str, view: ReadView) -> bytes:
        content = self.storage.read_view_artifact(artifact_id, view)
        # Downloads are attachments, never executable inline stored content.
        return content
