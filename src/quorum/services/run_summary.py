"""Bounded indexed inputs for scenario-owned run summaries, without archive replay."""
import json
from typing import Any

from quorum.core.extensions import load_plugin
from quorum.services.critical_analysis import CriticalAnalysis
from quorum.services.explorer import ExplorerService
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import InvalidQuery
from quorum.storage.queries import ReadView


class RunSummary:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage

    @read_snapshot
    def report(self, run_id: str, view: ReadView) -> dict[str, Any]:
        run = self.explorer.run(run_id, view)["data"]
        try:
            plugin = load_plugin(run["config_json"]["scenario"])
        except (ValueError, KeyError):
            # The optional pack summary cannot be regenerated without its
            # provider. Recorded evidence remains valid and accessible.
            return dict(data=None, meta=self.explorer.metadata(view))
        coverage = CriticalAnalysis(self.explorer).coverage(run_id, view)
        if not coverage or coverage["critical"] != "available" or not plugin.summary_record_kinds():
            return dict(data=None, meta=self.explorer.metadata(view))
        records = []

        def collect(**filters):
            cursor = None
            while True:
                page = self.store.query_analysis(run_id, after=cursor, limit=1000, **filters)
                records.extend(page["items"])
                if len(records) > 25000:
                    raise InvalidQuery("Run summary exceeds 25,000 indexed records; use paginated timeline and charts")
                cursor = page["next_cursor"]
                if not cursor:
                    break

        collect(namespace=run["config_json"]["scenario"], kind=plugin.summary_record_kinds())
        if event_types := plugin.summary_event_types(records):
            collect(kind="event", event_type=event_types)
        collect(kind="model_call")
        data = plugin.run_summary(run["config_json"], records)
        if len(json.dumps(data).encode()) > 8 * 1024 * 1024:
            raise InvalidQuery("Run summary exceeds the 8 MiB response budget; use paginated timeline and charts")
        return dict(data=data, meta=self.explorer.metadata(view))
