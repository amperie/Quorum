"""Pinned, bounded analysis access without replay or archive reconstruction."""
import json
from typing import Any

from quorum.services.explorer import ExplorerService
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import Conflict, NotFound


def redacted_content_summary(content):
    """Render the framework's own redaction record, not the original/source message."""
    from quorum.core.presentation import EventSummary

    if not isinstance(content, dict) or content.get("type") != "quorum.core.spaces.RedactedPayload" or content.get("version") != 1:
        return None
    fields = content["fields"]["fields"]["tuple"]
    retained = {}
    for field in fields[:50]:
        if field.get("type") != "quorum.core.spaces.VisibleField" or field.get("version") != 1:
            return None
        record = field["fields"]
        value = record["value"]
        retained[str(record["name"]).replace("_", " ").capitalize()] = (
            str(value)[:500] if type(value) in (str, int, float, bool) or value is None else "Structured value — inspect recorded evidence")
    return EventSummary(title="Redacted message", fields=retained,
        items=("Only the fields retained in this recorded payload are shown. The removed content is not present.",))

class CriticalAnalysis:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage

    def coverage(self, run_id, view):
        self.explorer.run(run_id, view)
        coverage = self.store.analysis_publication(run_id)
        if coverage and (coverage["source_commit_seq"], coverage["source_commit_hash"]) != (
                view.runs[run_id].commit_seq, view.runs[run_id].commit_hash):
            raise Conflict("Analysis publication differs from the pinned run; refresh")
        return coverage

    def materialize(self, run_id, view) -> dict[str, Any]:
        self.coverage(run_id, view)
        return dict(data=self.store.request_archive_materialization(run_id), meta=self.explorer.metadata())

    def job(self, run_id, view) -> dict[str, Any]:
        if run_id not in view.runs:
            raise NotFound("Run is outside the selected view")
        return dict(data=self.store.archive_job(run_id), meta=self.explorer.metadata())

    @read_snapshot
    def page(self, run_id, view, *, kind=None, actor_id=None, space_id=None, start_us=0, end_us=None, cursor=None, limit=100, routine=True, flow="all") -> dict[str, Any]:
        self.coverage(run_id, view)
        timeline = kind == "timeline"
        if timeline:
            kind = ("event", "model_call")
        if kind in ("communication", "delivery"):
            limit = min(limit, 25)
        filters = {}
        if kind == "communication":
            config = self.explorer.run(run_id, view)["data"]["config_json"]
            actors = tuple(a["actor_id"] for a in config.get("actors", []))
            if flow == "agents" or actor_id and flow != "updates":
                filters["publication_authors"] = (actor_id,) if actor_id else actors
            if flow == "updates":
                filters["excluded_authors"] = actors
                filters["publication_stages"] = ("source", "published")
                topology = config.get("engine", {}).get("information_spaces") or {}
                if actor_id or space_id:
                    sources = {space_id} if space_id else {s["space_id"] for s in topology.get("spaces", []) if actor_id in s.get("readers", [])}
                    # Include upstream sources; these are configured paths, not proof of receipt.
                    while True:
                        expanded = sources | {r["source"] for r in topology.get("routes", []) if r["destination"] in sources}
                        if expanded == sources:
                            break
                        sources = expanded
                    space_id = tuple(sorted(sources))
            actor_id = None  # Publication authors are recorded on the message, not necessarily the event.
        result = self.store.query_analysis(run_id, kind=kind, actor_id=actor_id, space_id=space_id,
            start_us=start_us, end_us=end_us, after=json.loads(cursor) if cursor else None, limit=limit, **filters)
        if (timeline or kind == "event") and not routine:
            # Bounded scanning preserves pagination without reading the archive.
            for attempt in range(10):
                result["items"] = [r for r in result["items"] if not (r["payload"].get("presentation") or {}).get("routine")]
                if result["items"] or not result["next_cursor"] or attempt == 9:
                    break
                result = self.store.query_analysis(run_id, kind=kind, actor_id=actor_id, space_id=space_id,
                    start_us=start_us, end_us=end_us, after=result["next_cursor"], limit=limit)
        if kind in ("communication", "delivery"):
            from quorum.core.extensions import load_plugin
            from quorum.storage.analysis_content import read_contents
            config = self.explorer.run(run_id, view)["data"]["config_json"]
            try:
                plugin = load_plugin(config["scenario"])
            except ValueError:
                plugin = None
            summaries = {}
            contents = read_contents(self.store, run_id,
                [r["payload"]["content_key"] for r in result["items"] if r["payload"].get("content_key")])
            for row in result["items"]:
                key = row["payload"].get("content_key")
                if key and key not in summaries:
                    content = contents[key]
                    try:
                        summary = redacted_content_summary(content) or (plugin.communication_summary(content, config) if plugin else None)
                    except (ValueError, TypeError, KeyError, AttributeError):
                        summary = None  # Interpretation must not block the recorded evidence.
                    summaries[key] = summary.model_dump() if summary else None
                row["payload"] = {**row["payload"], "presentation": summaries.get(key)}
        return dict(data=result["items"], meta=self.explorer.metadata(view), page=dict(
            next_cursor=json.dumps(result["next_cursor"]) if result["next_cursor"] else None,
            coverage=result["coverage"]))

    @read_snapshot
    def content(self, run_id, view, key) -> dict[str, Any]:
        if not self.coverage(run_id, view):
            raise NotFound("Critical analysis is unavailable")
        return dict(data=self.store.read_analysis_content(run_id, key), meta=self.explorer.metadata(view))
