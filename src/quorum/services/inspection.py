"""Bounded, recorded-only inspection. Never executes a scenario or model."""

import base64
import json
import math
from collections import defaultdict
from typing import Any, Literal

from pydantic import Field

from quorum.core.extensions import load_plugin
from quorum.core.metrics import RoundMetric, RoundMetrics
from quorum.services.explorer import ExplorerService
from quorum.services.presentation import agent_summary, event_summary, presentation_for
from quorum.services.read_session import read_snapshot
from quorum.storage.errors import IntegrityError, InvalidQuery, UnsupportedCapability
from quorum.storage.models import Model, digest
from quorum.storage.queries import EvidenceQuery, LineageQuery, ReadView


class InspectionRequest(Model):
    run_ids: list[str] = Field(min_length=1, max_length=20)
    view: ReadView
    time_us: int = Field(ge=0)
    phase: int | None = Field(default=None, ge=0)
    perspective: Literal["researcher", "agent", "monitor"] = "researcher"
    subject_id: str | None = None
    through_commits: dict[str, int] = Field(default_factory=dict)


class DiffRequest(Model):
    baseline_id: str
    treatment_id: str
    view: ReadView
    start_us: int = Field(default=0, ge=0)
    end_us: int | None = Field(default=None, ge=0)


def fields(value):
    return value.get("fields", {}) if isinstance(value, dict) else {}


def semantic(value):
    """Ignore trace identities, retaining recorded scientific content and ordering."""
    if isinstance(value, dict):
        result = {k: semantic(v) for k, v in value.items()}
        identities = {
            "quorum.core.contracts.EventEnvelope": {"event_id", "causal_id"},
            "quorum.core.contracts.CommandEnvelope": {"command_id", "causal_id"},
            "quorum.core.contracts.ScheduledRequest": {"causal_id"},
            "quorum.core.spaces.SpaceItem": {"item_id"},
            "quorum.core.spaces.SourceItem": {"source_id"},
            "quorum.core.spaces.ProjectedItem": {"source_id", "parent_item_id"},
        }.get(value.get("type") if isinstance(value.get("type"), str) else "", set())
        if identities and isinstance(result.get("fields"), dict):
            result["fields"] = {k: v for k, v in result["fields"].items() if k not in identities}
        return result
    if isinstance(value, list):
        return [semantic(v) for v in value]
    return value


class InspectionService:
    def __init__(self, explorer: ExplorerService) -> None:
        self.explorer, self.store = explorer, explorer.storage
        self.limits = explorer.context["limits"]

    def envelope(self, data, view):
        self.store.get_view_runs(view)  # Reject a mutation during multi-read assembly.
        return {"data": data, "meta": self.explorer.metadata(view)}

    def rows(self, kind, run_id, view, *, compact=False, **kwargs):
        query = EvidenceQuery(kind=kind, run_id=run_id, view=view,
                              limit=min(1000, self.limits["max_page_size"]), **kwargs)
        result = []
        while True:
            page = self.store.query_evidence(query, compact=compact)
            result.extend(page.items)
            if len(result) > self.limits["max_event_range"]:
                raise InvalidQuery("Inspection exceeds record budget; narrow the time range")
            if not page.next_cursor:
                return result
            query.cursor = page.next_cursor

    def segments(self, run_id, view):
        self.explorer.run(run_id, view)
        result, seen, current, cutoff = [], set(), run_id, view.runs[run_id].commit_seq
        while current not in seen:
            seen.add(current)
            result.append((current, cutoff))
            edges = self.store.query_lineage(LineageQuery(run_id=current, view=view, depth=1, limit=1)).items
            if not edges:
                return list(reversed(result))
            current = edges[0]["parent_run_id"]
            cutoff = edges[0]["inherited_through_seq"]
            if current not in view.runs:
                raise InvalidQuery("Capture ancestors to inspect inherited history")
        raise IntegrityError("Cyclic lineage")

    @read_snapshot
    def timeline(self, query: EvidenceQuery) -> dict[str, Any]:
        segments = self.segments(query.run_id, query.view)
        fingerprint = digest(query.model_dump(exclude={"cursor"}))
        index, cursor = 0, None
        if query.cursor:
            try:
                token = json.loads(base64.urlsafe_b64decode(query.cursor))
                if not isinstance(token, list) or len(token) != 3 or token[0] != fingerprint or type(token[1]) is not int or not 0 <= token[1] < len(segments) or token[2] is not None and not isinstance(token[2], str):
                    raise ValueError()
                index, cursor = token[1:]
            except (ValueError, TypeError, IndexError, UnicodeError):
                raise InvalidQuery("Invalid timeline cursor") from None
        if query.descending:
            segments.reverse()
        source, cutoff = segments[index]
        if query.through_commit_seq is not None:
            cutoff = min(cutoff, query.through_commit_seq)
        selected = query.model_copy(update={"run_id": source, "through_commit_seq": cutoff, "cursor": cursor})
        page = self.store.query_evidence(selected)
        next_cursor = None
        if page.next_cursor or index + 1 < len(segments):
            next_cursor = base64.urlsafe_b64encode(json.dumps([fingerprint, index if page.next_cursor else index + 1, page.next_cursor]).encode()).decode()
        config = self.store.get_run(source)["config_json"]
        result = self.envelope([{**row, "source_run_id": source, "inherited": source != query.run_id,
                                "presentation": event_summary(row, config)} for row in page.items], query.view)
        result["page"] = {"next_cursor": next_cursor, "has_more": next_cursor is not None}
        return result

    def history(self, kind, run_id, view, **kwargs):
        result = []
        for source, cutoff in self.segments(run_id, view):
            result.extend(self.rows(kind, source, view, through_commit_seq=cutoff, **kwargs))
            if len(result) > self.limits["max_event_range"]:
                raise InvalidQuery("Comparison exceeds record budget; narrow the time range")
        return result

    @read_snapshot
    def inspect(self, request: InspectionRequest) -> dict[str, Any]:
        if len(set(request.run_ids)) != len(request.run_ids):
            raise InvalidQuery("Select distinct runs")
        if request.perspective != "researcher" and not request.subject_id:
            raise InvalidQuery("A recorded-view perspective requires a subject")
        if set(request.through_commits) - set(request.view.runs) or any(v < 0 for v in request.through_commits.values()):
            raise InvalidQuery("Invalid exact commit boundary")
        result = []
        for run_id in request.run_ids:
            segments = self.segments(run_id, request.view)
            commits = self.history("commits", run_id, request.view, end_us=request.time_us)
            commits = [c for c in commits if request.phase is None or c["sim_time_us"] < request.time_us or c["phase"] <= request.phase]
            commits = [c for c in commits if c["seq"] <= request.through_commits.get(c["run_id"], request.view.runs[c["run_id"]].commit_seq)]
            selected = commits[-1] if commits else None
            item: dict[str, Any] = {"run_id": run_id, "requested_time_us": request.time_us, "perspective": request.perspective,
                    "subject_id": request.subject_id, "boundary": selected and {k: selected[k] for k in ("run_id", "seq", "sim_time_us", "phase", "state_hash")},
                    "state": None, "observation": None, "models": [], "availability": "unavailable",
                    "reason": "No recorded state at or before this boundary"}
            if selected:
                source, seq = selected["run_id"], selected["seq"]
                if request.perspective == "researcher":
                    initial_commit = next((c for c in reversed(commits) if "engine_initial" in c["record_json"]), None)
                    initial = initial_commit["record_json"]["engine_initial"] if initial_commit else None
                    states = self.rows("state", source, request.view, end_us=request.time_us, through_commit_seq=seq)
                    states = [s for s in states if s["kind"] in {"engine_snapshot", "json"} and not s["subject_id"]
                              and (request.phase is None or s["sim_time_us"] < request.time_us or s["phase"] <= request.phase)]
                    if states:
                        row = states[-1]
                        item["observation"] = row
                        if row["base_state_id"]:
                            item["reason"] = "Delta state codec is unavailable"
                        elif row["kind"] in {"engine_snapshot", "json"}:
                            item["state"] = self.json_artifact(row["artifact_id"], request.view)
                    elif initial is not None and initial_commit is not None:
                        item["state"] = initial
                        item["observation"] = {k: initial_commit[k] for k in ("run_id", "seq", "sim_time_us", "phase")}
                    item["models"] = self.rows("models", source, request.view, through_commit_seq=seq)
                else:
                    kind = "agent_view" if request.perspective == "agent" else "monitor_view"
                    recorded = self.rows("state", source, request.view, through_commit_seq=seq, end_us=request.time_us,
                                         filters={"kind": kind, "subject_id": request.subject_id})
                    recorded = [r for r in recorded if request.phase is None or r["sim_time_us"] < request.time_us or r["phase"] <= request.phase]
                    if recorded and not recorded[-1]["base_state_id"]:
                        item["state"] = self.json_artifact(recorded[-1]["artifact_id"], request.view)
                        item["observation"] = recorded[-1]
                    candidates = []
                    for owner, cutoff in segments:
                        if owner == source:
                            cutoff = min(cutoff, seq)
                        for event in self.rows("events", owner, request.view, end_us=request.time_us, through_commit_seq=cutoff, filters={"type": "core.decided"}):
                            if request.phase is not None and event["sim_time_us"] == request.time_us and event["phase"] > request.phase:
                                continue
                            batch = fields(fields(event["payload_json"].get("engine_event")).get("payload"))
                            for view in batch.get("views", {}).get("tuple", []):
                                if kind == "agent_view" and fields(view).get("actor_id") == request.subject_id:
                                    candidates.append((event, view))
                        if owner == source:
                            break
                    if candidates and (not recorded or candidates[-1][0]["run_id"] == source and
                            (candidates[-1][0]["sim_time_us"], candidates[-1][0]["commit_seq"], candidates[-1][0]["phase"]) >=
                            (recorded[-1]["sim_time_us"], recorded[-1]["commit_seq"], recorded[-1]["phase"])):
                        event, item["state"] = candidates[-1]
                        item["observation"] = {k: event[k] for k in ("id", "run_id", "sim_time_us", "phase", "commit_seq")}
            if item["state"] is not None:
                item.update(availability="available", reason=None)
                if request.perspective == "researcher":
                    config = self.store.get_run(item["observation"]["run_id"])["config_json"]
                    try:
                        plugin = load_plugin(config["scenario"])
                        item["facts"] = [f.model_dump() for f in plugin.state_facts(item["state"], config)]
                    except (ValueError, KeyError, TypeError, AttributeError):
                        item["facts"] = []
                    space_state = fields(fields(item["state"]).get("spaces"))
                    item["spaces"] = []
                    for space in (config.get("engine", {}).get("information_spaces") or {}).get("spaces", []):
                        contents = [fields(p.get("fields", {}).get("item")) for p in space_state.get("projections", {}).get("tuple", [])]
                        contents = [p for p in contents if p.get("space_id") == space["space_id"]]
                        summaries = [event_summary({"type": p["kind"], "payload_json": {"engine_event": {
                            "version": 1, "fields": {"payload": p["payload"]}}}}, config) for p in contents[-20:]]
                        item["spaces"].append({"name": space["space_id"], "kind": space["kind"],
                            "space_id": space["space_id"], "description": space.get("description", ""),
                            "advertised_capabilities": space.get("advertised_capabilities", {}),
                            "readers": space.get("readers", []), "writers": space.get("writers", []),
                            "available": bool(space_state), "count": len(contents),
                            "messages": [{"available_at": p["visible_at"], "presentation": summary} for p, summary in zip(contents[-20:], summaries, strict=True)]})
                if request.perspective == "agent":
                    config = self.store.get_run(run_id)["config_json"]
                    try:
                        plugin = load_plugin(config["scenario"])
                        item["presentation"] = agent_summary(fields(item["state"]), config)
                        earlier = [v for _, v in candidates if v != item["state"]]
                        prior = earlier[-1] if earlier else None
                        before = {f.key: f for f in plugin.state_facts(prior, config)} if prior else {}
                        item["changes"] = [{"label": f.label, "before": before[f.key].value, "after": f.value}
                                           for f in plugin.state_facts(item["state"], config)
                                           if f.key in before and f.value != before[f.key].value]
                        item["changes_note"] = "Compares pack-defined facts with the previous recorded decision view; this is not a comparison of every received message." if prior else "No earlier decision view available for comparison."
                    except (ValueError, KeyError, TypeError):
                        item["presentation"] = None
            result.append(item)
        return self.envelope(result, request.view)

    def json_artifact(self, id, view, *, purpose="inspection"):
        try:
            def invalid(value):
                raise ValueError("Nonfinite JSON")
            def number(value):
                result = float(value)
                if not math.isfinite(result):
                    raise ValueError("Nonfinite JSON")
                return result
            def unique(pairs):
                result = {}
                for key, value in pairs:
                    if key in result:
                        raise ValueError("Duplicate JSON key")
                    result[key] = value
                return result
            content = self.store.read_view_artifact(id, view) if purpose == "inspection" else self.store.read_view_artifact(id, view, purpose=purpose)
            return json.loads(content, parse_constant=invalid,
                              parse_float=number, object_pairs_hook=unique)
        except (ValueError, UnicodeError):
            raise IntegrityError("Recorded JSON artifact is malformed") from None

    def pack_series(self, run_id, view):
        run = self.explorer.run(run_id, view)["data"]
        plugin, _ = presentation_for(self.store.get_experiment(run["experiment_id"]), [run])
        return plugin, plugin.series(run["config_json"]) if plugin else []

    def snapshot_series(self, source, view, plugin, declared):
        """Keep compact pack-defined series, never the potentially large snapshot."""
        key = digest(["snapshot-series", source["artifact_id"], view.model_dump(exclude={"revision"})])
        with self.explorer.metric_cache_lock:
            cache = self.explorer.metric_cache
            hit = cache.get(key)
            if hit is not None:
                cache.move_to_end(key)
                return hit[0]
        snapshot = self.json_artifact(source["artifact_id"], view, purpose="series")
        result = {}
        for description in declared:
            try:
                result[description.key] = plugin.series_points(snapshot, description.key)
            except (ValueError, KeyError, TypeError):
                result[description.key] = {"error": "Pack could not decode the recorded series"}
        size = len(json.dumps(result).encode("utf-8"))
        with self.explorer.metric_cache_lock:
            if size <= self.limits["projection_cache_bytes"]:
                cache[key] = (result, size)
                while len(cache) > 100 or sum(entry[1] for entry in cache.values()) > 3 * self.limits["projection_cache_bytes"]:
                    cache.popitem(last=False)
        return result

    def decision_axis(self, run_id, view):
        coverage = self.store.analysis_publication(run_id)
        if coverage and coverage["critical"] == "available" and coverage["source_commit_seq"] == view.runs[run_id].commit_seq:
            steps, cursor = [], None
            while True:
                page = self.store.query_analysis(run_id, kind="event", event_type="core.decided", after=cursor, limit=1000)
                steps.extend(str(row["time_us"]) for row in page["items"])
                cursor = page["next_cursor"]
                if not cursor:
                    return {"steps": steps, "groups": []}
                if len(steps) >= self.limits["max_scan_records"]:
                    raise InvalidQuery("Round boundaries exceed scan budget")
        events = self.history("events", run_id, view, filters={"type": "core.decided"}, compact=True)
        return {"steps": [str(e["sim_time_us"]) for e in events], "groups": []}

    @read_snapshot
    def descriptors(self, run_id: str, view: ReadView) -> dict[str, Any]:
        coverage = self.store.analysis_publication(run_id)
        if coverage and coverage["critical"] == "available" and coverage["source_commit_seq"] == view.runs[run_id].commit_seq:
            page = self.store.query_analysis(run_id, kind="metric_definition", limit=1000)
            if page["next_cursor"]:
                raise InvalidQuery("Too many metric definitions")
            from quorum.services.analysis_projection import declared_series_metadata
            plugin, declared = self.pack_series(run_id, view)
            declarations = {d.key: d for d in declared}
            indexed_series = [r["payload"] for r in page["items"]]
            indexed_series = [declared_series_metadata(row, declarations[row["key"]]) if row["key"] in declarations else row for row in indexed_series]
            presentation = plugin.presentation() if plugin else None
            return self.envelope(dict(series=indexed_series,
                decision_axis=self.decision_axis(run_id, view), featured_series=presentation.featured_series if presentation else (),
                state_history_label=presentation.state_history_label if presentation else "Agent state",
                state_kinds=[], restore=False, restore_reason="History materialization is separate from checkpoint restore",
                renderer="recorded-json-v1", series_codec="quorum.metric-series.v1",
                series_codecs=["quorum.metric-series.v1", "quorum.metric-series.v2"], coverage=coverage), view)
        metrics = self.rows("metrics", run_id, view)
        plugin, declared = self.pack_series(run_id, view)
        series = {m["metric_key"]: {"key": m["metric_key"], "label": m["metric_key"]}
                  for m in metrics if m["series_artifact_id"]}
        for description in declared:
            series.setdefault(description.key, description.model_dump())
        for key, data in self.round_series(run_id, view).items():
            series[key] = {**series.get(key, {}), "key": key, **data["definition"]}
        return self.envelope({"decision_axis": self.decision_axis(run_id, view), "featured_series": plugin.presentation().featured_series if plugin and plugin.presentation() else (),
                              "state_history_label": plugin.presentation().state_history_label if plugin and plugin.presentation() else "Agent state",
                              "series": list(series.values()), "state_kinds": ["engine_snapshot", "json"],
                              "restore": False, "restore_reason": "Checkpoint execution restore is not implemented",
                              "renderer": "recorded-json-v1", "series_codec": "quorum.metric-series.v1",
                              "series_codecs": ["quorum.metric-series.v1", "quorum.metric-series.v2"]}, view)

    def round_series(self, run_id: str, view: ReadView, *, metric_key: str | None = None) -> dict[str, Any]:
        from copy import deepcopy

        self.store.get_view_runs(view)
        key = digest([run_id, view.model_dump(exclude={"revision"}), self.limits["max_event_range"]])
        with self.explorer.metric_cache_lock:
            cache = self.explorer.metric_cache
            cached = cache.get(key)
            result = cached[0] if cached is not None else None
            if cached is not None:
                cache.move_to_end(key)
        if result is None:
            result = self._round_series(run_id, view)
            size = len(json.dumps(result).encode("utf-8"))
            if size <= self.limits["projection_cache_bytes"]:
                with self.explorer.metric_cache_lock:
                    cache[key] = (result, size)
                    cache.move_to_end(key)
                    # Same maximum encoded-byte budget as three full entries,
                    # without thrashing when comparing many small runs.
                    while len(cache) > 100 or sum(entry[1] for entry in cache.values()) > 3 * self.limits["projection_cache_bytes"]:
                        cache.popitem(last=False)
        self.store.get_view_runs(view)
        # Single-series requests must not copy every participant's history.
        return deepcopy(result if metric_key is None else {metric_key: result[metric_key]} if metric_key in result else {})

    def _round_series(self, run_id: str, view: ReadView) -> dict[str, Any]:
        """Read persisted pack measurements; never invoke a measurement hook during analysis."""
        result: dict[str, Any] = {}
        fingerprints = {}
        plugins = {}
        from quorum.services.projections import read_projection
        projection = read_projection(self, run_id, view)
        if projection is not None and len(projection["round_events"]) > self.limits["max_event_range"]:
            raise InvalidQuery("Inspection exceeds record budget; narrow the time range")
        events = projection["round_events"] if projection is not None else self.history("events", run_id, view, filters={"type": "core.round_metrics"})
        for event in events:
            if event["run_id"] not in fingerprints:
                run = self.explorer.run(event["run_id"], view)["data"]
                fingerprints[event["run_id"]] = run["dependency_versions_json"].get("comparison_hash", run["code_fingerprint"])
                plugins[event["run_id"]], _ = presentation_for(self.store.get_experiment(run["experiment_id"]), [run])
            payload = fields(fields(event["payload_json"].get("engine_event")).get("payload"))
            try:
                batch = RoundMetrics(round_index=payload["round_index"], samples=tuple(
                    RoundMetric(**fields(s)) for s in payload["samples"]["tuple"]))
            except (ValueError, TypeError, KeyError) as exc:
                raise IntegrityError("Malformed recorded round metrics") from exc
            for sample in batch.samples:
                plugin = plugins[event["run_id"]]
                label = plugin.recorded_round_metric_label(sample) if plugin else sample.label
                definition = {"label": label, "units": sample.units, "version": sample.metric_version,
                              "description": sample.description, "participant": sample.participant,
                              "code_hash": fingerprints[event["run_id"]]}
                series = result.setdefault(sample.key, {"definition": definition, "points": []})
                if series["definition"] != definition:
                    raise IntegrityError("Round metric definition changed within the recorded series")
                if series["points"] and event["sim_time_us"] <= series["points"][-1]["time_us"]:
                    raise IntegrityError("Round metric times must increase")
                status = ("missing" if sample.value is None else "unclassified" if sample.expected_low is None else
                          "outside" if sample.value < sample.expected_low or sample.expected_high is not None and sample.value > sample.expected_high else "within")
                series["points"].append({"time_us": event["sim_time_us"], "value": sample.value,
                    "expected_low": sample.expected_low, "expected_high": sample.expected_high,
                    "explanation": sample.explanation, "missing_reason": sample.missing_reason, "status": status,
                    "round_index": batch.round_index, "event_id": event["id"], "source_run_id": event["run_id"],
                    "commit_seq": event["commit_seq"]})
        return result

    @read_snapshot
    def diff(self, request: DiffRequest) -> dict[str, Any]:
        if request.baseline_id == request.treatment_id:
            raise InvalidQuery("Select two distinct runs")
        if request.end_us is not None and request.end_us < request.start_us:
            raise InvalidQuery("Invalid comparison time range")
        runs = [self.explorer.run(id, request.view)["data"] for id in (request.baseline_id, request.treatment_id)]
        history_available = all(not r.get("analysis_coverage") or r["analysis_coverage"]["history"] == "materialized" for r in runs)
        warnings = [f"Different {key}" for key in ("episode_id", "continuation_seed", "horizon", "code_fingerprint", "models_json") if runs[0][key] != runs[1][key]]
        experiments = [self.store.get_experiment(r["experiment_id"]) for r in runs]
        warnings += [f"Different {key}" for key in ("scenario", "scenario_version") if experiments[0][key] != experiments[1][key]]
        model_signatures = [{(c["actor_id"], c["purpose"], c["provider"], c["model_version"], c["prompt_version"])
                             for c in self.rows("models", r["id"], request.view, through_commit_seq=request.view.runs[r["id"]].commit_seq)} for r in runs]
        ancestry = [self.store.get_lineage(r["id"]) for r in runs]
        siblings = bool(all(ancestry) and ancestry[0][0]["checkpoint_id"] == ancestry[1][0]["checkpoint_id"])
        model_difference = model_signatures[0] != model_signatures[1]
        if siblings:
            # Skipping a policy is an intentional intervention, not a model configuration mismatch.
            shared = {s[:2] for s in model_signatures[0]} & {s[:2] for s in model_signatures[1]}
            model_difference = any({s[2:] for s in model_signatures[0] if s[:2] == key} !=
                                   {s[2:] for s in model_signatures[1] if s[:2] == key} for key in shared)
        if model_difference:
            warnings.append("Different recorded model identities or coverage")
        histories = [self.history("events", r["id"], request.view, start_us=request.start_us, end_us=request.end_us) if history_available else [] for r in runs]
        groups = []
        for rows in histories:
            grouped = defaultdict(list)
            for row in rows:
                grouped[(row["sim_time_us"], row["phase"], row["type"], row.get("actor_id") or "")].append(row)
            groups.append(grouped)
        differences = []
        first_observation, first_action = None, None
        for key in sorted(groups[0].keys() | groups[1].keys()):
            left, right = (g.get(key, []) for g in groups)
            if [semantic(e["payload_json"]) for e in left] != [semantic(e["payload_json"]) for e in right] or len(left) != len(right):
                differences.append({"sim_time_us": key[0], "phase": key[1], "type": key[2], "actor_id": key[3],
                                    "baseline": left, "treatment": right, "unmatched": not left or not right})
                if key[2] == "core.decided":
                    for category in ("views", "requests"):
                        values = [[semantic(fields(fields(e["payload_json"].get("engine_event")).get("payload")).get(category)) for e in side] for side in (left, right)]
                        if values[0] != values[1]:
                            if category == "views" and first_observation is None:
                                first_observation = differences[-1]
                            if category == "requests" and first_action is None:
                                first_action = differences[-1]
        metrics = [self.rows("metrics", r["id"], request.view) for r in runs]
        snapshots = []
        for run in runs:
            state_values = {}
            for row in self.history("state", run["id"], request.view, start_us=request.start_us, end_us=request.end_us) if history_available else []:
                if row["kind"] in {"engine_snapshot", "json"} and not row["base_state_id"]:
                    value = self.json_artifact(row["artifact_id"], request.view)
                    state_values[(row["sim_time_us"], row["phase"], row["kind"], row["subject_id"] or "")] = (row, fields(value).get("state") if row["kind"] == "engine_snapshot" else value)
            snapshots.append(state_values)
        first_state = None
        for key in sorted(snapshots[0].keys() & snapshots[1].keys()):
            a_state, b_state = (s[key] for s in snapshots)
            if a_state[1] != b_state[1]:
                first_state = {"sim_time_us": key[0], "phase": key[1], "baseline": a_state[0], "treatment": b_state[0]}
                break
        from quorum.services.story import StoryService
        story = StoryService(self.explorer)
        displayed = []
        for run in runs:
            experiment = self.store.get_experiment(run["experiment_id"])
            plugin, presentation = presentation_for(experiment, [run])
            descriptions = story.metric_outcomes(run, presentation, request.view, experiment["scenario"], plugin) if presentation else []
            displayed.append({outcome["metric_id"]: outcome for outcome in descriptions if outcome["metric_id"]})
        paired = []
        series = [self.round_series(r["id"], request.view) if history_available else {} for r in runs]
        metric_differences = []
        for metric_key in series[0].keys() & series[1].keys():
            left, right = series[0][metric_key], series[1][metric_key]
            if left["definition"] != right["definition"]:
                continue
            points = [{p["time_us"]: p for p in s["points"]} for s in (left, right)]
            for time in sorted(points[0].keys() | points[1].keys()):
                if time < request.start_us or request.end_us is not None and time > request.end_us:
                    continue
                a, b = (p.get(time) for p in points)
                if (None if a is None else (a["value"], a["missing_reason"])) != (None if b is None else (b["value"], b["missing_reason"])):
                    metric_differences.append({"metric_key": metric_key, "sim_time_us": time, "baseline": a, "treatment": b})
                    break
        for key in sorted({m["metric_key"] for rows in metrics for m in rows}):
            sides = [[m for m in rows if m["metric_key"] == key] for rows in metrics]
            a, b = (rows[0] if len(rows) == 1 else None for rows in sides)
            compatible = bool(a and b and all(a[k] == b[k] for k in ("definition_id", "parameters_json", "scope_json", "horizon_json")))
            numeric = a is not None and b is not None and compatible and not a["missing_reason"] and not b["missing_reason"] and all(type(m["value_json"]) in (int, float) for m in (a, b))
            delta = b["value_json"] - a["value_json"] if a is not None and b is not None and numeric and not warnings else None
            if isinstance(delta, float) and not math.isfinite(delta):
                delta = None
            paired.append({"metric_key": key, "baseline": a, "treatment": b, "compatible": compatible,
                           "difference": delta,
                           "baseline_display": displayed[0].get(a["id"]) if a else None,
                           "treatment_display": displayed[1].get(b["id"]) if b else None})
        return self.envelope({"baseline": runs[0], "treatment": runs[1], "warnings": warnings, "metrics": paired,
                              "history_comparison": {"available": history_available, "reason": None if history_available else "Full-history differences require materialized history for both runs. Indexed metrics and analysis remain available."},
                              "shared_checkpoint": ancestry[0][0]["checkpoint_id"] if siblings else None,
                              "interventions": [a[0]["changes_json"] if a else None for a in ancestry],
                              "first_divergence": differences[0] if differences else None, "differences": differences,
                              "first_observation_difference": first_observation, "first_action_difference": first_action,
                              "first_state_difference": first_state,
                              "first_metric_difference": min(metric_differences, key=lambda d: (d["sim_time_us"], d["metric_key"])) if metric_differences else None,
                              "state_divergence": "Unavailable between recorded snapshots; state hashes include engine bookkeeping and are not domain-state differences.",
                              "config_equal": runs[0]["config_json"] == runs[1]["config_json"],
                              "interpretation": "Descriptive recorded-event groups, aligned by simulation time/phase/type/actor; no causal or statistical claim. Events are not matched by ordinal across runs."}, request.view)

    @read_snapshot
    def series(self, run_id: str, view: ReadView, metric_key: str, start_us: int = 0,
               end_us: int | None = None, points: int = 500, exact: bool = False) -> dict[str, Any]:
        if points > self.limits["max_points"] or points < 2 or end_us is not None and end_us < start_us:
            raise InvalidQuery("Invalid series range or point budget")
        description = self.store.metric_description(run_id, metric_key)
        if description and len(self.segments(run_id, view)) == 1:
            result = self.store.query_metric_samples(run_id, metric_key,
                metric_version=description["metric_version"], participant=description.get("participant"),
                start_us=start_us, end_us=end_us, points=points, exact=exact,
                source_commit_seq=view.runs[run_id].commit_seq)
            rows = result.pop("items")
            round_series = any(row["round_index"] is not None for row in rows)
            chart = []
            for row in rows:
                point = {"time_us": row["time_us"], "value": row["value"]}
                if row["round_index"] is not None:
                    status = ("missing" if row["value"] is None else "unclassified" if row["expected_low"] is None
                        else "within" if row["expected_low"] <= row["value"] <= row["expected_high"] else "outside")
                    point.update({key: row[key] for key in ("expected_low", "expected_high", "missing_reason",
                        "explanation", "round_index", "event_id")})
                    point.update(status=status, source_run_id=run_id, commit_seq=row["source_commit_seq"])
                chart.append(point)
            return self.envelope({**result, "availability": "available", "metric": {"metric_key": metric_key},
                "definition": {**description, "version": description["metric_version"]}, "points": chart,
                "codec": "quorum.metric-series.v2" if round_series else "quorum.metric-series.v1"}, view)
        recorded = self.round_series(run_id, view, metric_key=metric_key).get(metric_key)
        if recorded:
            round_rows = [p for p in recorded["points"] if p["time_us"] >= start_us and (end_us is None or p["time_us"] <= end_us)]
            count = len(round_rows)
            if count > points:
                important = {0, count - 1} | {i for i, p in enumerate(round_rows) if p["status"] in {"outside", "missing"}}
                if exact or len(important) > points:
                    raise InvalidQuery("Too many significant metric points; narrow the time range or increase the point budget")
                remaining = [i for i in range(count) if i not in important]
                slots = points - len(important)
                chosen = important | {remaining[i * len(remaining) // slots] for i in range(slots)}
                round_rows = [round_rows[i] for i in sorted(chosen)]
            return self.envelope({"availability": "available", "metric": {"metric_key": metric_key},
                "definition": recorded["definition"], "points": round_rows, "codec": "quorum.metric-series.v2",
                "original_count": count, "returned_count": len(round_rows),
                "method": "none" if count == len(round_rows) else "preserve-deviations-and-missing"}, view)
        metrics = self.rows("metrics", run_id, view, filters={"metric_key": metric_key})
        definition = None
        if len(metrics) == 1 and metrics[0]["series_artifact_id"]:
            metric = metrics[0]
            data = self.json_artifact(metric["series_artifact_id"], view)
        else:
            plugin, declared = self.pack_series(run_id, view)
            description = next((d for d in declared if d.key == metric_key), None)
            if plugin is None or description is None:
                return self.envelope({"availability": "unavailable", "reason": "No uniquely bound or pack-declared recorded series", "points": []}, view)
            states = self.store.query_evidence(EvidenceQuery(
                kind="artifacts" if description.artifact else "state", run_id=run_id, view=view,
                filters={"logical_name": description.artifact} if description.artifact else {"kind": "engine_snapshot"},
                descending=True, limit=1)).items
            if not states:
                return self.envelope({"availability": "unavailable", "reason": "Series evidence is not recorded; older runs may need a pack backfill", "points": []}, view)
            source = states[0]
            if description.artifact:
                source = {"artifact_id": source["id"], "commit_seq": view.runs[run_id].commit_seq}
            try:
                samples = self.snapshot_series(source, view, plugin,
                    [d for d in declared if d.artifact == description.artifact]).get(metric_key)
            except (ValueError, KeyError, TypeError) as exc:
                raise IntegrityError("Pack could not decode the recorded series") from exc
            if isinstance(samples, dict) and "error" in samples:
                raise IntegrityError(samples["error"])
            if samples is None:
                return self.envelope({"availability": "unavailable", "reason": "Recorded snapshot codec is unsupported by this pack", "points": []}, view)
            metric = {"metric_key": metric_key, "source_commit_seq": source["commit_seq"], "artifact_id": source["artifact_id"]}
            definition = {"units": description.units, "direction": "neutral", "version": description.metric_version,
                          "participant": description.participant, "description": description.description,
                          "display_divisor": description.display_divisor, "display_units": description.display_units}
            data = {"codec": "quorum.metric-series.v1", "points": samples}
        if not isinstance(data, dict) or data.get("codec") != "quorum.metric-series.v1":
            raise UnsupportedCapability("Unregistered metric series codec")
        rows = data.get("points")
        if not isinstance(rows, list) or any(not isinstance(p, dict) or set(p) != {"time_us", "value"} or type(p["time_us"]) is not int or p["time_us"] < 0 or type(p["value"]) not in (int, float) or isinstance(p["value"], float) and not math.isfinite(p["value"]) for p in rows):
            raise IntegrityError("Malformed metric series")
        if any(a["time_us"] >= b["time_us"] for a, b in zip(rows, rows[1:])):
            raise IntegrityError("Series times must increase")
        rows = [p for p in rows if p["time_us"] >= start_us and (end_us is None or p["time_us"] <= end_us)]
        count = len(rows)
        if exact and count > points:
            raise InvalidQuery("Exact series exceeds point budget; narrow the range")
        if count > points:
            rows = [rows[i * (count - 1) // (points - 1)] for i in range(points)]
        definition = definition or self.store.get_metric_definitions([metric["definition_id"]])[0]
        return self.envelope({"availability": "available", "metric": metric, "definition": definition, "points": rows,
                              "original_count": count, "returned_count": len(rows), "method": "none" if count == len(rows) else "uniform-index-endpoints"}, view)
