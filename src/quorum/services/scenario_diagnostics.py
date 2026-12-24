"""Resolve a trusted optional diagnostic reader against recorded scenario/version."""
from typing import Any

from quorum.services.explorer import ExplorerService
from quorum.services.presentation import presentation_for
from quorum.services.read_session import read_snapshot
from quorum.storage.queries import ReadView


class ScenarioDiagnostics:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer = explorer
        self.store = explorer.storage

    @read_snapshot
    def read(self, run_id: str, view: ReadView, **options: Any) -> dict[str, Any]:
        run = self.explorer.run(run_id, view)["data"]
        experiment = self.store.get_experiment(run["experiment_id"])
        plugin, _ = presentation_for(experiment, [run])
        reader = plugin.diagnostics_reader(self.explorer) if plugin else None
        if reader is None:
            return {"data": {"status": "unavailable", "message": "No compatible scenario diagnostics are declared."},
                    "meta": self.explorer.metadata(view)}
        return reader.read(run_id, view, **options)

    @read_snapshot
    def experiment(self, experiment_id: str, cursor: str | None = None) -> dict[str, Any]:
        recorded = self.explorer.experiment(experiment_id)
        plugin, _ = presentation_for(recorded["data"], [])
        reader = plugin.diagnostics_reader(self.explorer) if plugin else None
        if reader is None:
            return {"data": {"status": "unavailable", "message": "No compatible scenario diagnostics are declared."},
                    "meta": recorded["meta"]}
        return reader.experiment(experiment_id, cursor)
