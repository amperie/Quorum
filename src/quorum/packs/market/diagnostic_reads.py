"""Bounded reads of precomputed diagnostics; never reconstruct evidence on HTTP reads."""

import json
from collections import defaultdict
from functools import lru_cache
from typing import Any, Callable, Protocol, cast
from uuid import UUID, uuid5

from quorum.packs.market.allocation_diagnostics import NAME, VERSION, ratio
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import IntegrityError, InvalidQuery
from quorum.storage.models import Page
from quorum.storage.queries import DiscoveryQuery, EvidenceQuery, ReadView, ViewRequest


class _DiagnosticStorage(Protocol):
    """Typed surface of the existing gradually typed storage interface."""
    def query_evidence(self, query: EvidenceQuery) -> Page: ...
    def read_view_artifact(self, artifact_id: str, view: ReadView) -> bytes: ...
    def get_experiment(self, id: str) -> dict[str, Any]: ...
    def discover(self, query: DiscoveryQuery) -> Page: ...


@lru_cache(maxsize=16)
def decode(content: bytes) -> Any:
    # Strictly bounded by read(), immutable bytes make cross-store caching safe.
    return json.loads(content)


class MarketDiagnostics:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer = explorer
        self.store: _DiagnosticStorage = explorer.storage
        inspector = InspectionService(explorer)
        # Existing generic read envelope pins the revision; use only this
        # typed adapter instead of extending the storage contract for a pack.
        self.envelope = cast(Callable[[dict[str, Any], ReadView], dict[str, Any]], inspector.envelope)

    def artifact(self, run_id: str, view: ReadView, name: str) -> Any:
        page = self.store.query_evidence(
            EvidenceQuery(
                kind="artifacts", run_id=run_id, view=view, filters={"logical_name": name}, limit=1
            )
        )
        if not page.items:
            return None
        item = page.items[0]
        if item["size_bytes"] > 2 * 1024 * 1024:
            raise InvalidQuery("Diagnostic artifact exceeds the 2 MiB read budget")
        return decode(self.store.read_view_artifact(item["id"], view))

    def summary(self, run_id: str, view: ReadView) -> dict[str, Any]:
        run = self.explorer.run(run_id, view)["data"]
        saved = self.artifact(run_id, view, NAME)
        if saved is None:
            saved = self.artifact(run_id, view, "market.diagnostics.v1.json")
        if saved is None:
            return dict(
                status="processing" if run["status"] in {"running", "queued"} else "unavailable",
                message="Diagnostics are published after recording. Older portfolio runs need an offline backfill.",
            )
        if saved.get("version") not in {1, VERSION}:
            return dict(
                status="unavailable", message="Diagnostics need a version-compatible backfill."
            )
        if saved["commit_count"] + 1 != view.runs[run_id].commit_seq:
            raise InvalidQuery("Diagnostic boundary differs from captured run; refresh or backfill")
        return dict(saved, status="ready", run_status=run["status"])

    @read_snapshot
    def read(
        self,
        run_id: str,
        view: ReadView,
        *,
        section: str = "summary",
        offset: int = 0,
        period: int | None = None,
        symbol: str | None = None,
        agent: str | None = None,
        kind: str | None = None,
    ) -> dict[str, Any]:
        if section not in {"summary", "events", "holdings"} or offset < 0:
            raise InvalidQuery("Invalid diagnostic page")
        saved = self.summary(run_id, view)
        if saved["status"] != "ready":
            return self.envelope(saved, view)
        if section == "summary":
            cells = sorted(saved["time_cells"], key=lambda c: (c["symbol"], c["period"])) if "time_cells" in saved else saved["cells"]
            data = {k: v for k, v in saved.items() if k not in {"cells", "time_cells", "pages"}}
            data.update(
                time_binned="time_cells" in saved,
                cells=cells[offset : offset + 100],
                cell_count=len(cells),
                next_offset=offset + 100 if offset + 100 < len(cells) else None,
                event_pages=len(saved["pages"]),
            )
        elif section == "holdings":
            cell = next(
                (c for c in saved.get("time_cells", saved["cells"]) if c["period"] == period and c["symbol"] == symbol), None
            )
            if cell is None:
                raise InvalidQuery("Unknown stock/period")
            rows = self.artifact(run_id, view, cell["holdings_artifact"])
            if rows is None:
                raise IntegrityError("Diagnostic holdings missing")
            data = dict(
                status="ready",
                rows=rows[offset : offset + 100],
                next_offset=offset + 100 if offset + 100 < len(rows) else None,
            )
        else:
            time_cell = next((c for c in saved.get("time_cells", [])
                              if c["period"] == period and (symbol is None or c["symbol"] == symbol)), None)
            if "time_cells" in saved and period is not None and time_cell is None:
                raise InvalidQuery("Unknown stock/time period")
            filters = {
                k: v
                for k, v in dict(period=None if time_cell else period, symbol=symbol, agent=agent, kind=kind).items()
                if v is not None
            }
            # Page headers prune without opening event bodies. Read at most one 50-row body.
            pages = [p for p in saved["pages"] if all(v in p[k + "s"] for k, v in filters.items())]
            def in_window(time: int) -> bool:
                return bool(time_cell is None or (time_cell["start_us"] <= time and (
                    time < time_cell["end_us"] or time == time_cell["end_us"] == saved["end_us"])))
            if time_cell:
                pages = [p for p in pages if p["end_us"] >= time_cell["start_us"]
                         and (p["start_us"] < time_cell["end_us"] or in_window(p["start_us"]))]
            rows = self.artifact(run_id, view, pages[offset]["name"]) if offset < len(pages) else []
            if rows is None:
                raise IntegrityError("Diagnostic evidence page missing")
            data = dict(
                status="ready",
                rows=[r for r in rows if in_window(r["time_us"]) and all(r[k] == v for k, v in filters.items())],
                next_offset=offset + 1 if offset + 1 < len(pages) else None,
            )
            data["rows"] = [
                dict(
                    r,
                    source_artifact_id=str(
                        uuid5(UUID(run_id), "artifact:model-" + r["model_key"] + "-record.json")
                    ),
                )
                if r.get("model_key")
                else r
                for r in data["rows"]
            ]
            data["rows"] = [dict(r,source_event_id=str(uuid5(UUID(run_id),r["event_id"])))
                if r["kind"] in {"execution","harmful_execution"} else r for r in data["rows"]]
        return self.envelope(data, view)

    @read_snapshot
    def experiment(self, experiment_id: str, cursor: str | None = None) -> dict[str, Any]:
        self.store.get_experiment(experiment_id)
        page = self.store.discover(
            DiscoveryQuery(filters={"experiment_id": experiment_id}, limit=20, cursor=cursor)
        )
        rows = []
        groups: dict[tuple[str, int], dict[str, Any]] = defaultdict(
            lambda: dict(available_minor=0, realized_minor=0, runs=0, contributors=[]))
        models: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for run in page.items:
            view = self.explorer.capture(ViewRequest(run_ids=[run["id"]]))
            saved = self.summary(run["id"], view)
            row = dict(
                run_id=run["id"], name=run["name"], run_status=run["status"], status=saved["status"]
            )
            if saved["status"] == "ready":
                row.update(
                    {
                        k: saved[k]
                        for k in ("efficiency_percent", "available_minor", "realized_minor")
                    }
                )
                for cell in saved["cells"]:
                    key = cell["symbol"], cell["period"]
                    groups[key]["available_minor"] += cell["available_minor"]
                    groups[key]["realized_minor"] += cell["realized_minor"]
                    groups[key]["runs"] += 1
                    groups[key]["contributors"].append(dict(run_id=run["id"],name=run["name"],
                        efficiency_percent=cell["efficiency_percent"],recovery_us=cell["recovery_us"],
                        available_minor=cell["available_minor"],realized_minor=cell["realized_minor"]))
                for agent in saved["agents"].values():
                    model = agent.get("model", "unrecorded")
                    for key, value in agent.items():
                        if type(value) is int:
                            models[model][key] += value
            rows.append(row)
        cells = [
            dict(
                symbol=s,
                period=p,
                **v,
                efficiency_percent=ratio(v["realized_minor"], v["available_minor"]),
            )
            for (s, p), v in sorted(groups.items())
        ]
        return dict(
            data=dict(
                runs=rows,
                cells=cells[:100],
                cells_truncated=len(cells) > 100,
                models=dict(models),
                next_cursor=page.next_cursor,
                scope="This page of up to 20 runs; unavailable runs excluded from aggregates.",
                ready=sum(r["status"] == "ready" for r in rows),
            ),
            meta=self.explorer.metadata(),
        )
