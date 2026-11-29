"""Bounded summaries of recorded evidence; no simulation or provider execution."""
from collections import Counter
from typing import Any, Literal

from pydantic import Field

from quorum.core.extensions import load_plugin
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService, fields
from quorum.services.presentation import delivery_summary, event_summary
from quorum.storage.errors import InvalidQuery
from quorum.storage.models import Model, digest
from quorum.storage.queries import EvidenceQuery, ReadView


class OverviewRequest(Model):
    run_id: str
    view: ReadView
    start_us: int = Field(default=0, ge=0)
    end_us: int | None = Field(default=None, ge=0)
    bins: int = Field(default=40, ge=1, le=100)
    participant: str = ""
    cohort: str = ""
    symbol: str = ""
    group_by: Literal["policy", "information"] = "policy"


def records(inspector, kind, run_id, view, **kwargs):
    """Stream pinned lineage in storage pages, bounded by the scan budget."""
    scanned = 0
    for source, cutoff in inspector.segments(run_id, view):
        query = EvidenceQuery(kind=kind, run_id=source, view=view,
            through_commit_seq=cutoff, limit=min(200, inspector.limits["max_page_size"]), **kwargs)
        while True:
            page = inspector.store.query_evidence(query)
            scanned += len(page.items)
            if scanned > inspector.limits["max_scan_records"]:
                raise InvalidQuery("Overview exceeds scan budget; narrow the time range")
            for row in page.items:
                yield {**row, "source_run_id": source, "inherited": source != run_id}
            if not page.next_cursor:
                break
            query.cursor = page.next_cursor


def cohorts(config, group_by="policy"):
    spaces = (config.get("engine", {}).get("information_spaces") or {}).get("spaces", [])
    return {a["actor_id"]: a["policy"] if group_by == "policy" else
            ", ".join(sorted(s["space_id"] for s in spaces if a["actor_id"] in s.get("readers", []))) or "Legacy public/private feeds"
            for a in config.get("actors", [])}


def identities(row):
    p = row.get("presentation") or {}
    actors = set(p.get("participants", ()))
    if row.get("actor_id"):
        actors.add(row["actor_id"])
    payload = fields(fields(row.get("payload_json", {}).get("engine_event")).get("payload"))
    symbol = row.get("symbol", payload.get("symbol", payload.get("asset_id", "")))
    return actors, symbol


def interpreted(inspector, run_id, view):
    """Cache compact projections only, scoped to an authenticated explorer and pinned view."""
    explorer = inspector.explorer
    inspector.store.get_view_runs(view)
    key = digest([run_id, view.model_dump()])
    with explorer.event_cache_lock:
        if key in explorer.event_cache:
            if len(explorer.event_cache[key]) > inspector.limits["max_scan_records"]:
                raise InvalidQuery("Overview exceeds scan budget")
            explorer.event_cache.move_to_end(key)
            yield from explorer.event_cache[key]
            return
        configs, plugins, publications = {}, {}, {}
        cached = []
        cacheable = True
        for row in records(inspector, "events", run_id, view):
            source = row["source_run_id"]
            if source not in configs:
                configs[source] = explorer.run(source, view)["data"]["config_json"]
                try:
                    plugins[source] = load_plugin(configs[source]["scenario"])
                except (ValueError, KeyError):
                    plugins[source] = None
            row["presentation"] = event_summary(row, configs[source], plugins[source])
            payload = fields(fields(row.get("payload_json", {}).get("engine_event")).get("payload"))
            if row["type"] in {"core.publish", "core.space_projected"}:
                message = payload.get("message_id", fields(payload.get("item")).get("item_id"))
                if message:
                    publications[message] = {"presentation": {k: v for k, v in (row["presentation"] or {}).items() if k not in {"items", "sections"}}}
            elif row["type"] in {"core.delivered", "core.delivery_skipped", "core.held"}:
                publication = publications.get(payload.get("message_id"))
                if publication:
                    row["presentation"] = delivery_summary(row, publication)
            compact = {k: v for k, v in row.items() if k != "payload_json"}
            compact["symbol"] = payload.get("symbol", payload.get("asset_id", ""))
            compact["price"] = payload.get("price")
            if compact["presentation"]:
                compact["presentation"] = {k: v for k, v in compact["presentation"].items() if k not in {"items", "sections"}}
            if cacheable:
                cached.append(compact)
                if len(cached) > 10000:
                    cached.clear()
                    cacheable = False
            yield compact
        inspector.store.get_view_runs(view)
        if cacheable:
            explorer.event_cache[key] = tuple(cached)
            while len(explorer.event_cache) > 3:
                explorer.event_cache.popitem(last=False)


class OverviewService:
    def __init__(self, explorer: ExplorerService) -> None:
        self.inspector = InspectionService(explorer)

    def run(self, request: OverviewRequest):
        i = self.inspector
        run = i.explorer.run(request.run_id, request.view)["data"]
        end = request.end_us if request.end_us is not None else run["horizon"]
        if end < request.start_us:
            raise InvalidQuery("Invalid overview range")
        config = run["config_json"]
        memberships = cohorts(config, request.group_by)
        bins: list[dict[str, Any]] = [{"start_us": request.start_us + (end-request.start_us+1)*b//request.bins,
                 "end_us": request.start_us + (end-request.start_us+1)*(b+1)//request.bins-1,
                 "count": 0, "categories": {}, "attention": 0} for b in range(request.bins)]
        counts: Counter[str] = Counter()
        actors: dict[str, Any] = {}
        symbols = set()
        signals: list[dict[str, Any]] = []
        total = 0
        last_prices: dict[str, int] = {}
        decision_events = {}
        for row in interpreted(i, request.run_id, request.view):
            source = row["source_run_id"]
            if not request.start_us <= row["sim_time_us"] <= end:
                continue
            participants, symbol = identities(row)
            if row["type"] == "core.decided":
                decision_events[(source, row["sim_time_us"])] = row["id"]
            if symbol:
                symbols.add(symbol)
            if (request.participant and request.participant not in participants
                    or request.cohort and not any(memberships.get(a) == request.cohort for a in participants)
                    or request.symbol and symbol != request.symbol):
                continue
            total += 1
            category = (row["presentation"] or {}).get("category", "Other")
            counts[category] += 1
            for actor in participants:
                entry = actors.setdefault(actor, {"id": actor, "cohort": memberships.get(actor, "Other"), "events": 0, "categories": Counter()})
                entry["events"] += 1
                entry["categories"][category] += 1
            band = bins[min(request.bins-1, (row["sim_time_us"]-request.start_us)*request.bins//(end-request.start_us+1))]
            band["count"] += 1
            band["categories"][category] = band["categories"].get(category, 0) + 1
            jump = False
            if row["type"] == "market.trade" and type(row.get("price")) is int:
                previous = last_prices.get(symbol)
                jump = bool(previous and abs(row["price"]-previous)*100 >= previous)
                last_prices[symbol] = row["price"]
            if jump or row["type"] in {"rejected", "core.agent_issue", "core.held"}:
                band["attention"] += 1
                if len(signals) < 30:
                    signals.append({"id": row["id"], "source_run_id": source, "sim_time_us": row["sim_time_us"],
                                    "type": row["type"], "label": "Trade price moved at least 1%" if jump else (row["presentation"] or {}).get("title", row["type"])})
        model_failures = 0
        for call in records(i, "models", request.run_id, request.view):
            time = config.get("engine", {}).get("start_time_us", 0) + call["decision_index"] * config.get("engine", {}).get("decision_interval_us", 1)
            if (call["status"] == "success" or not request.start_us <= time <= end
                    or request.participant and call["actor_id"] != request.participant
                    or request.cohort and memberships.get(call["actor_id"]) != request.cohort
                    or request.symbol):
                continue
            model_failures += 1
            if len(signals) < 30:
                signals.append({"id": decision_events.get((call["source_run_id"], time)), "source_run_id": call["source_run_id"],
                                "sim_time_us": time, "type": "model_failure", "label": f"Model attempt: {call['status']}"})
        for actor, cohort in memberships.items():
            actors.setdefault(actor, {"id": actor, "cohort": cohort, "events": 0, "categories": {}})
        groups: dict[str, Any] = {}
        for actor in actors.values():
            group = groups.setdefault(actor["cohort"], {"name": actor["cohort"], "agents": 0, "events": 0, "min_events": None, "max_events": 0})
            group["agents"] += 1
            group["events"] += actor["events"]
            group["min_events"] = min(group["min_events"] if group["min_events"] is not None else actor["events"], actor["events"])
            group["max_events"] = max(group["max_events"], actor["events"])
        return i.envelope({"bins": [b for b in bins if b["end_us"] >= b["start_us"]], "total": total,
            "categories": dict(counts), "agents": sorted(actors.values(), key=lambda a: a["id"]),
            "cohorts": list(groups.values()), "symbols": sorted(symbols), "signals": signals,
            "attention_count": sum(b["attention"] for b in bins) + model_failures, "model_failures": model_failures,
            "note": "Counts describe recorded events, not profit or causality. Cohort counts sum agent involvements. Attention: rejections, policy issues, holds, successive selected trade-price moves >=1%, and model failures (all-symbol view only); first 30 shown. Price moves use only the selected window."}, request.view)
