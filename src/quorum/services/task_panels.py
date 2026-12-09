"""Bounded recorded-artifact pages; domain interpretation stays in installed packs."""
from typing import Any

from quorum.core.extensions import load_plugin
from quorum.services.inspection import InspectionService
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import InvalidQuery, NotFound
from quorum.storage.queries import EvidenceQuery, ReadView


@read_snapshot
def panel_page(inspector: InspectionService, run_id: str, key: str, view: ReadView,
               offset: int = 0, limit: int = 25, focus: str | None = None) -> dict[str, Any]:
    if offset < 0 or not 1 <= limit <= 50:
        raise InvalidQuery("Panel page is outside allowed bounds")
    run = inspector.explorer.run(run_id, view)["data"]
    description = load_plugin(run["config_json"]["scenario"]).presentation()
    panel = next((p for p in description.panels if p.key == key), None) if description else None
    if panel is None:
        raise NotFound("Panel is not declared by this scenario")
    page = inspector.store.query_evidence(EvidenceQuery(kind="artifacts", run_id=run_id,
        view=view, filters={"logical_name": panel.artifact}, limit=1))
    if not page.items:
        raise NotFound("No panel evidence was recorded for this run")
    artifact_id = page.items[0]["id"]
    document = inspector.json_artifact(artifact_id, view)
    if not isinstance(document, dict) or document.get("schema_version") != panel.schema_version:
        return inspector.envelope({"panel": panel.model_dump(), "rows": [], "total": 0,
            "offset": offset, "artifact_id": artifact_id, "unsupported": True}, view)
    rows = document.get("rows")
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise InvalidQuery("Panel evidence must contain a list of row objects")
    if focus is not None:
        matches = [i for i, row in enumerate(rows) if row.get("id") == focus]
        if len(matches) != 1:
            raise NotFound("Source version is not uniquely recorded in this panel")
        offset = (matches[0] // limit) * limit
    return inspector.envelope({"panel": panel.model_dump(), "rows": rows[offset:offset + limit],
        "total": len(rows), "offset": offset, "artifact_id": artifact_id, "unsupported": False}, view)
