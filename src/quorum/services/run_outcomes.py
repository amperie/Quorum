"""Pack-defined results from bounded, pinned artifacts; never execute a scenario."""
import json
from typing import Any

from quorum.core.extensions import load_plugin
from quorum.core.presentation import EventSection, OutcomeReport
from quorum.services.explorer import ExplorerService
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import InvalidQuery
from quorum.storage.queries import EvidenceQuery, ReadView


class RunOutcomes:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage

    @read_snapshot
    def report(self, run_id: str, view: ReadView) -> dict[str, Any]:
        run = self.explorer.run(run_id, view)["data"]
        config = run["config_json"]
        plugin = load_plugin(config["scenario"])
        artifacts = {}
        for name in dict.fromkeys(plugin.outcome_artifacts(config)):
            page = self.store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run_id,
                view=view, filters={"logical_name": name}, limit=1))
            if page.items:
                item = page.items[0]
                if item["size_bytes"] > 2 * 1024 * 1024:
                    raise InvalidQuery("Outcome artifact exceeds the 2 MiB read budget")
                artifacts[name] = json.loads(self.store.read_view_artifact(item["id"], view))
        report = plugin.outcomes(config, artifacts)
        if report is None:
            report = OutcomeReport(sections=(EventSection(title="Results unavailable",
                items=("This scenario pack has not supplied an outcome report. Recorded state remains available below.",)),))
        return dict(data=report.model_dump(), meta=self.explorer.metadata(view))

    @read_snapshot
    def final_state(self, run_id: str, view: ReadView, cursor: str | None = None) -> dict[str, Any]:
        from quorum.services.critical_analysis import CriticalAnalysis
        run = self.explorer.run(run_id, view)["data"]
        if self.store.analysis_publication(run_id):
            page = CriticalAnalysis(self.explorer).page(run_id, view, kind="state_fact", cursor=cursor, limit=50)
            page["data"] = [row["payload"] for row in page["data"]]
            return page
        offset = int(cursor or "0")
        if offset < 0:
            raise InvalidQuery("Invalid state cursor")
        page = self.store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run_id, view=view,
            filters={"logical_name": "final_state.json"}, limit=1))
        facts = []
        if page.items:
            item = page.items[0]
            if item["size_bytes"] > 16 * 1024 * 1024:
                raise InvalidQuery("Final state exceeds the 16 MiB read budget; use technical evidence")
            snapshot = json.loads(self.store.read_view_artifact(item["id"], view))
            plugin = load_plugin(run["config_json"]["scenario"])
            facts = [f.model_dump() for f in plugin.state_facts(snapshot, run["config_json"])]
        return dict(data=facts[offset:offset+50], meta=self.explorer.metadata(view),
            page=dict(next_cursor=str(offset+50) if len(facts)>offset+50 else None))
