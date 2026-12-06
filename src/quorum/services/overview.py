"""Bounded summaries of recorded evidence; no simulation or provider execution."""
from bisect import bisect_right
from collections import Counter
from typing import Any, Literal

from pydantic import Field

from quorum.core.extensions import load_plugin
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService, fields
from quorum.services.presentation import delivery_summary, event_summary, presentation_for
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import InvalidQuery
from quorum.storage.models import Model, canonical, digest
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
    event_type: str = ""
    category: str = ""
    space: str = ""
    routine: bool = True
    group_by: Literal["policy", "information"] = "policy"
    axis_mode: Literal["steps", "time"] = "time"


def records(inspector, kind, run_id, view, **kwargs):
    """Stream pinned lineage in storage pages, bounded by the scan budget."""
    scanned = 0
    for source, cutoff in inspector.segments(run_id, view):
        query = EvidenceQuery(kind=kind, run_id=source, view=view,
            through_commit_seq=cutoff, limit=min(1000, inspector.limits["max_page_size"]), **kwargs)
        while True:
            page = inspector.store.query_evidence(query, shared_payloads=True) if kind == "events" else inspector.store.query_evidence(query)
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
    symbol = p.get("dimension", "")
    return actors, symbol


def compact_event(row, config, plugin, publications):
    row["presentation"] = event_summary(row, config, plugin)
    payload = fields(fields(row.get("payload_json", {}).get("engine_event")).get("payload"))
    if row["type"] == "core.space_projected" and row["presentation"] and payload.get("route_id"):
        route = next((r for r in (config.get("engine", {}).get("information_spaces") or {}).get("routes", [])
                      if r["route_id"] == payload["route_id"] and r.get("version", 1) == payload.get("route_version")), None)
        if route:
            changes = ["Removed fields: " + ", ".join(t["fields"]) if t["kind"] == "redact"
                       else f"Delay: {t['delay_us']} µs" for t in route.get("transforms", []) if t["kind"] != "identity"]
            row["presentation"]["fields"].update({"Transfer": f"{route['source']} → {route['destination']}",
                "Transformation": "; ".join(changes) or "Contents unchanged (identity route)"})
    if row["type"] in {"core.publish", "core.space_projected"}:
        message = payload.get("message_id", fields(payload.get("item")).get("item_id"))
        if message:
            publications[message] = {"presentation": {k: v for k, v in (row["presentation"] or {}).items() if k not in {"items", "sections"}}}
    elif row["type"] in {"core.delivered", "core.delivery_skipped", "core.held"}:
        publication = publications.get(payload.get("message_id"))
        if publication:
            row["presentation"] = delivery_summary(row, publication)
    compact = {k: v for k, v in row.items() if k != "payload_json"}
    if (row.get("presentation") or {}).get("space"):
        stage = {"core.space_source": "published", "core.space_write": "published",
                 "core.space_projected": "routed" if payload.get("route_id") else "published",
                 "core.delivery_skipped": "issue", "core.held": "issue"}.get(row["type"])
        if row["type"] == "core.delivered":
            stage = "delivered" if payload.get("delivered") is True else "issue"
        if stage:
            compact["information_stage"] = stage
    if compact["presentation"]:
        compact["presentation"] = {k: v for k, v in compact["presentation"].items() if k not in {"items", "sections"}}
    return compact


def interpreted(inspector, run_id, view):
    """Cache compact projections only, scoped to an authenticated explorer and pinned view."""
    explorer = inspector.explorer
    inspector.store.get_view_runs(view)
    key = digest([run_id, view.model_dump(exclude={"revision"})])
    with explorer.event_cache_lock:
        hit = explorer.event_cache.get(key)
        if hit is not None:
            explorer.event_cache.move_to_end(key)
    if hit is not None:
        if len(hit) > inspector.limits["max_scan_records"]:
            raise InvalidQuery("Overview exceeds scan budget")
        yield from hit
        return
    from quorum.services.projections import read_projection
    projection = read_projection(inspector, run_id, view)
    if projection is not None:
        rows = projection["rows"]
        if len(rows) > inspector.limits["max_scan_records"]:
            raise InvalidQuery("Overview exceeds scan budget")
        if len(canonical(rows)) <= inspector.limits["projection_cache_bytes"]:
            with explorer.event_cache_lock:
                explorer.event_cache[key] = tuple(rows)
                while len(explorer.event_cache) > 3:
                    explorer.event_cache.popitem(last=False)
        yield from rows
        return
    configs, plugins, publications = {}, {}, {}
    cached = []
    cached_bytes = 0
    cacheable = True
    for row in records(inspector, "events", run_id, view):
        source = row["source_run_id"]
        if source not in configs:
            configs[source] = explorer.run(source, view)["data"]["config_json"]
            try:
                plugins[source] = load_plugin(configs[source]["scenario"])
            except (ValueError, KeyError):
                plugins[source] = None
        compact = compact_event(row, configs[source], plugins[source], publications)
        if cacheable:
            cached.append(compact)
            cached_bytes += len(canonical(compact))
            if cached_bytes > inspector.limits["projection_cache_bytes"]:
                cached.clear()
                cacheable = False
        yield compact
    inspector.store.get_view_runs(view)
    if cacheable:
        with explorer.event_cache_lock:
            explorer.event_cache[key] = tuple(cached)
            while len(explorer.event_cache) > 3:
                explorer.event_cache.popitem(last=False)

class OverviewService:
    def __init__(self, explorer: ExplorerService) -> None:
        self.inspector = InspectionService(explorer)

    @read_snapshot
    def activity(self, request: OverviewRequest):
        """Whole-window activity, independent of the event detail page."""
        i = self.inspector
        run = i.explorer.run(request.run_id, request.view)["data"]
        end = request.end_us if request.end_us is not None else run["horizon"]
        if end < request.start_us:
            raise InvalidQuery("Invalid activity range")
        span = end - request.start_us + 1
        count = min(request.bins, span)
        bins = [{"start_us": request.start_us + span * b // count,
                 "end_us": request.start_us + span * (b + 1) // count - 1, "count": 0}
                for b in range(count)]
        for row in interpreted(i, request.run_id, request.view):
            if (not request.start_us <= row["sim_time_us"] <= end
                    or request.event_type and row["type"] != request.event_type
                    or not request.routine and not request.event_type and (row["presentation"] or {}).get("routine")):
                continue
            index = min(count - 1, ((row["sim_time_us"] - request.start_us + 1) * count - 1) // span)
            bins[index]["count"] += 1
        return i.envelope({"bins": bins, "total": sum(b["count"] for b in bins)}, request.view)

    @read_snapshot
    def run(self, request: OverviewRequest):
        i = self.inspector
        run = i.explorer.run(request.run_id, request.view)["data"]
        end = request.end_us if request.end_us is not None else run["horizon"]
        if end < request.start_us:
            raise InvalidQuery("Invalid overview range")
        config = run["config_json"]
        _, presentation = presentation_for(i.store.get_experiment(run["experiment_id"]), [run])
        memberships = cohorts(config, request.group_by)
        rows = tuple(interpreted(i, request.run_id, request.view))
        steps = [row["sim_time_us"] for row in rows if row["type"] == "core.decided"]
        task_rounds = [{"label": row["presentation"]["task_round"], "start_us": row["sim_time_us"]}
                       for row in rows if (row.get("presentation") or {}).get("task_round")]
        span = end - request.start_us + 1
        count = min(request.bins, span)
        bins: list[dict[str, Any]] = [{"start_us": request.start_us + span*b//count,
                 "end_us": request.start_us + span*(b+1)//count-1,
                 "count": 0, "categories": {}, "attention": 0} for b in range(count)]
        if request.axis_mode == "steps" and steps:
            boundaries = sorted({request.start_us, *(t for t in steps if request.start_us < t <= end)})
            count = min(request.bins, len(boundaries))
            selected = [boundaries[n * len(boundaries) // count] for n in range(count)] + [end + 1]
            bins = [{"start_us": a, "end_us": b - 1, "count": 0, "categories": {}, "attention": 0}
                    for a, b in zip(selected, selected[1:])]
        counts: Counter[str] = Counter()
        actors: dict[str, Any] = {}
        symbols = set()
        spaces = set()
        facets: Counter[str] = Counter()
        signals: list[dict[str, Any]] = []
        total = 0
        last_values: dict[str, int] = {}
        decision_events = {}
        boundaries = [band["start_us"] for band in bins]
        for row in rows:
            source = row["source_run_id"]
            if not request.start_us <= row["sim_time_us"] <= end:
                continue
            participants, symbol = identities(row)
            if row["type"] == "core.decided":
                decision_events[(source, row["sim_time_us"])] = row["id"]
            if symbol:
                symbols.add(symbol)
            p = row["presentation"] or {}
            space = p.get("space") or row.get("space_id") or ""
            if space:
                spaces.add(space)
            if (request.participant and request.participant not in participants
                    or request.cohort and not any(memberships.get(a) == request.cohort for a in participants)
                    or request.symbol and symbol != request.symbol
                    or request.space and space != request.space
                    or not request.routine and p.get("routine")):
                continue
            category = (row["presentation"] or {}).get("category", "Other")
            facets[category] += 1
            if request.category and request.category != category:
                continue
            total += 1
            counts[category] += 1
            for actor in participants:
                entry = actors.setdefault(actor, {"id": actor, "cohort": memberships.get(actor, "Other"), "events": 0, "categories": Counter()})
                entry["events"] += 1
                entry["categories"][category] += 1
                entry["first_event_us"] = min(entry.get("first_event_us", row["sim_time_us"]), row["sim_time_us"])
                entry["last_event_us"] = max(entry.get("last_event_us", row["sim_time_us"]), row["sim_time_us"])
            band = bins[bisect_right(boundaries, row["sim_time_us"]) - 1]
            band["count"] += 1
            band["categories"][category] = band["categories"].get(category, 0) + 1
            jump = False
            value = (row["presentation"] or {}).get("attention_value")
            if presentation and presentation.attention_change_percent and type(value) is int:
                previous = last_values.get(symbol)
                jump = bool(previous and abs(value-previous)*100 >= abs(previous)*presentation.attention_change_percent)
                last_values[symbol] = value
            if jump or row["type"] in {"rejected", "core.agent_issue", "core.held"}:
                band["attention"] += 1
                if len(signals) < 30:
                    signals.append({"id": row["id"], "source_run_id": source, "sim_time_us": row["sim_time_us"],
                                    "type": row["type"], "label": presentation.attention_label if jump and presentation else (row["presentation"] or {}).get("title", row["type"])})
        model_failures = 0
        for call in records(i, "models", request.run_id, request.view):
            time = config.get("engine", {}).get("start_time_us", 0) + call["decision_index"] * config.get("engine", {}).get("decision_interval_us", 1)
            if (call["status"] == "success" or not request.start_us <= time <= end
                    or request.participant and call["actor_id"] != request.participant
                    or request.cohort and memberships.get(call["actor_id"]) != request.cohort
                    or request.symbol or request.category or request.space):
                continue
            model_failures += 1
            if len(signals) < 30:
                signals.append({"id": decision_events.get((call["source_run_id"], time)), "source_run_id": call["source_run_id"],
                                "sim_time_us": time, "type": "model_failure", "label": f"Model attempt: {call['status']}"})
        for actor, cohort in memberships.items():
            actors.setdefault(actor, {"id": actor, "cohort": cohort, "events": 0, "categories": {}})
        configured = {a["actor_id"]: a for a in config.get("actors", [])}
        for actor in actors.values():
            definition = configured.get(actor["id"], {})
            actor.update(display_name=definition.get("display_name") or actor["id"],
                         description=definition.get("description", ""),
                         metadata=definition.get("metadata", {}), policy=definition.get("policy", ""))
        groups: dict[str, Any] = {}
        for actor in actors.values():
            group = groups.setdefault(actor["cohort"], {"name": actor["cohort"], "agents": 0, "events": 0, "min_events": None, "max_events": 0})
            group["agents"] += 1
            group["events"] += actor["events"]
            group["min_events"] = min(group["min_events"] if group["min_events"] is not None else actor["events"], actor["events"])
            group["max_events"] = max(group["max_events"], actor["events"])
        for index, task_round in enumerate(task_rounds):
            task_round["end_us"] = task_rounds[index + 1]["start_us"] - 1 if index + 1 < len(task_rounds) else run["horizon"]
        return i.envelope({"bins": [b for b in bins if b["end_us"] >= b["start_us"]], "total": total,
            "decision_axis": {"steps": [str(t) for t in steps], "groups": task_rounds},
            "presentation": presentation.model_dump() if presentation else {},
            "categories": dict(counts), "category_counts": dict(facets), "spaces": sorted(spaces),
            "agents": sorted(actors.values(), key=lambda a: a["id"]),
            "cohorts": list(groups.values()), "symbols": sorted(symbols), "signals": signals,
            "attention_count": sum(b["attention"] for b in bins) + model_failures, "model_failures": model_failures,
            "note": "Counts describe recorded events, not profit or causality. Cohort counts sum agent involvements. Attention: rejections, policy issues, holds, pack-declared value changes, and model failures (without subject, category or space filters); first 30 shown. Value changes use only the selected window."}, request.view)
