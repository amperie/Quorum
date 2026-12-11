"""Pinned, bounded analysis access without replay or archive reconstruction."""
import json
from typing import Any

from quorum.services.explorer import ExplorerService
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import Conflict, NotFound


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
    def page(self, run_id, view, *, kind=None, actor_id=None, space_id=None, start_us=0, end_us=None, cursor=None, limit=100, routine=True) -> dict[str, Any]:
        self.coverage(run_id, view)
        result = self.store.query_analysis(run_id, kind=kind, actor_id=actor_id, space_id=space_id,
            start_us=start_us, end_us=end_us, after=json.loads(cursor) if cursor else None, limit=limit)
        if kind == "event" and not routine:
            # Bounded scanning preserves pagination without reading the archive.
            for attempt in range(10):
                result["items"] = [r for r in result["items"] if not (r["payload"].get("presentation") or {}).get("routine")]
                if result["items"] or not result["next_cursor"] or attempt == 9:
                    break
                result = self.store.query_analysis(run_id, kind=kind, actor_id=actor_id, space_id=space_id,
                    start_us=start_us, end_us=end_us, after=result["next_cursor"], limit=limit)
        return dict(data=result["items"], meta=self.explorer.metadata(view), page=dict(
            next_cursor=json.dumps(result["next_cursor"]) if result["next_cursor"] else None,
            coverage=result["coverage"]))

    @read_snapshot
    def content(self, run_id, view, key) -> dict[str, Any]:
        if not self.coverage(run_id, view):
            raise NotFound("Critical analysis is unavailable")
        return dict(data=self.store.read_analysis_content(run_id, key), meta=self.explorer.metadata(view))
