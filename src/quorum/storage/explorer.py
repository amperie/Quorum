"""Shared explorer reads performed inside the selected backend transaction."""

import base64
import json
from copy import deepcopy

from .errors import AccessDenied, Conflict, InvalidQuery, NotFound
from .models import Page, canonical, digest
from .queries import Boundary, DiscoveryQuery, EvidenceQuery, LineageQuery, ReadView, ViewRequest

FILTERS = {
    "experiments": {"id", "scenario", "scenario_version", "version"},
    "episodes": {"id", "experiment_id", "split", "template_id", "campaign_kind", "seed"},
    "runs": {"id", "experiment_id", "episode_id", "status", "arm", "config_hash", "scenario", "scenario_version", "split", "template_id", "campaign_kind"},
    "events": {"id", "actor_id", "space_id", "type"}, "commits": {"id"},
    "state": {"id", "kind", "subject_id"}, "metrics": {"id", "metric_key", "definition_id", "role"},
    "models": {"id", "actor_id", "purpose", "status"},
    "artifacts": {"id", "logical_name", "kind"}, "checkpoints": {"id", "completeness"},
    "links": {"source_event_id", "target_event_id"}, "dependencies": {"artifact_id", "required_artifact_id"},
}
TABLE = {"commits": "run_commits", "state": "state_records", "metrics": "metric_results",
         "models": "model_calls", "links": "event_links", "dependencies": "artifact_dependencies"}


class ExplorerReads:
    def get_public_context(self):
        self._researcher()
        with self._transaction() as state:
            return {**deepcopy(state["meta"]), "limits": self.config.query.model_dump(),
                    "capabilities": {"read_only": True, "restore": False, "uncertainty": False},
                    "access": self.access.role, "read_consistency": "revision-pinned"}

    def _read_rows(self, state, table):
        if len(state[table]) > self.config.query.max_scan_records:
            raise InvalidQuery("Read exceeds configured scan budget")
        return state[table].values()

    def _event_high(self, state, ids):
        high = dict.fromkeys(ids, 0)
        for event in self._read_rows(state, "events"):
            if event["run_id"] in high:
                high[event["run_id"]] = max(high[event["run_id"]], event["seq"])
        return high

    def _evidence_rows(self, state, query):
        return self._read_rows(state, TABLE.get(query.kind, query.kind))

    def _bound_model_calls(self, state, run_id, cutoff):
        return {b["model_call_id"] for b in self._read_rows(state, "commit_model_calls")
                if b["run_id"] == run_id and state["run_commits"][b["commit_id"]]["seq"] <= cutoff}

    def _page_offset(self, state, query):
        if query.limit > self.config.query.max_page_size:
            raise InvalidQuery("Page exceeds configured limit")
        fingerprint = digest(query.model_dump(exclude={"cursor"}))
        prefix = [state["meta"]["store_id"], state["meta"]["revision"], fingerprint]
        offset = 0
        if query.cursor:
            try:
                token = json.loads(base64.urlsafe_b64decode(query.cursor))
                if not isinstance(token, list) or len(token) != 4 or type(token[3]) is not int or token[3] < 0:
                    raise ValueError()
            except (ValueError, TypeError, UnicodeError):
                raise InvalidQuery("Invalid cursor") from None
            if token[:3] != prefix:
                raise Conflict("Cursor changed; refresh the query")
            offset = token[3]
        return offset, prefix

    def _read_page(self, state, query, rows):
        offset, prefix = self._page_offset(state, query)
        cursor = base64.urlsafe_b64encode(canonical([*prefix, offset + query.limit])).decode() if offset + query.limit < len(rows) else None
        return Page(items=deepcopy(rows[offset:offset + query.limit]), next_cursor=cursor)

    def _read_match(self, query, row):
        if set(query.filters) - FILTERS[query.kind]:
            raise InvalidQuery("Unknown filter")
        return all(row.get(key) == value for key, value in query.filters.items())

    def discover(self, query):
        self._researcher()
        query = DiscoveryQuery.model_validate(query)
        if set(query.filters) - FILTERS[query.kind]:
            raise InvalidQuery("Unknown filter")
        if query.sort == "status" and query.kind != "runs":
            raise InvalidQuery("Status sorting requires runs")
        with self._transaction() as state:
            rows = []
            metrics = {}
            if query.kind == "runs" and query.metric_keys:
                for metric in self._read_rows(state, "metric_results"):
                    if metric["metric_key"] in query.metric_keys:
                        metrics.setdefault(metric["run_id"], []).append(metric)
            for original in self._read_rows(state, query.kind):
                row = dict(original)
                if row.get("deleting") or row.get("status") == "deleting":
                    continue
                if query.kind == "runs":
                    experiment = state["experiments"][row["experiment_id"]]
                    row = {**experiment, **state["episodes"][row["episode_id"]], **row, "experiment_name": experiment["name"]}
                    row["summary_metrics"] = metrics.get(row["id"], [])
                name = row.get("name", row.get("episode_key", ""))
                if self._read_match(query, row) and query.search.casefold() in name.casefold():
                    rows.append(row)
            rows.sort(key=lambda r: (r.get(query.sort, r.get("episode_key", "")), r["id"]), reverse=query.descending)
            return self._read_page(state, query, rows)

    def get_experiment(self, id):
        return self._read_root("experiments", id)

    def get_episode(self, id):
        return self._read_root("episodes", id)

    def _read_root(self, table, id):
        self._researcher()
        with self._transaction() as state:
            if id not in state[table]:
                raise NotFound("Record not found")
            return deepcopy(state[table][id])

    def capture_read_view(self, request):
        self._researcher()
        request = ViewRequest.model_validate(request)
        with self._transaction() as state:
            ids = set(request.run_ids)
            if len(ids) != len(request.run_ids):
                raise InvalidQuery("Duplicate selected runs")
            if request.include_ancestors:
                edges = list(self._read_rows(state, "run_lineage"))
                while True:
                    parents = {edge["parent_run_id"] for edge in edges if edge["child_run_id"] in ids}
                    if parents <= ids:
                        break
                    ids |= parents
                    if len(ids) > self.config.query.max_selected_runs:
                        raise InvalidQuery("Lineage exceeds selected-run budget")
            if len(ids) > self.config.query.max_selected_runs:
                raise InvalidQuery("Too many selected runs")
            high = self._event_high(state, ids)
            runs = {}
            for id in sorted(ids):
                row = self._run(state, id)
                runs[id] = Boundary(commit_seq=row["last_commit_seq"], commit_hash=row["last_commit_hash"], event_seq=high[id])
            return ReadView(store_id=state["meta"]["store_id"], revision=state["meta"]["revision"], runs=runs)

    def _check_view(self, state, view, run_id=None):
        if view.store_id != state["meta"]["store_id"] or view.revision != state["meta"]["revision"]:
            raise Conflict("Read view changed; refresh all panels")
        if len(view.runs) > self.config.query.max_selected_runs or run_id is not None and run_id not in view.runs:
            raise InvalidQuery("Run is outside the read view")
        for id, boundary in view.runs.items():
            row = self._run(state, id)
            if (row["last_commit_seq"], row["last_commit_hash"]) != (boundary.commit_seq, boundary.commit_hash):
                raise Conflict("Invalid read boundary")
        high = self._event_high(state, view.runs)
        if any(boundary.event_seq != high[id] for id, boundary in view.runs.items()):
            raise Conflict("Invalid event boundary")

    def get_view_runs(self, view):
        self._researcher()
        view = ReadView.model_validate(view)
        with self._transaction() as state:
            self._check_view(state, view)
            return [deepcopy(self._run(state, id)) for id in view.runs]

    def query_evidence(self, query, *, shared_payloads=False, compact=False):
        self._researcher()
        query = EvidenceQuery.model_validate(query)
        if set(query.filters) - FILTERS[query.kind]:
            raise InvalidQuery("Unknown filter")
        if query.kind in {"models", "artifacts", "links", "dependencies", "metrics"} and (query.start_us or query.end_us is not None):
            raise InvalidQuery("This evidence has no direct simulation timestamp; use a commit boundary")
        with self._transaction() as state:
            self._check_view(state, query.view, query.run_id)
            boundary = query.view.runs[query.run_id]
            cutoff = min(boundary.commit_seq, query.through_commit_seq if query.through_commit_seq is not None else boundary.commit_seq)
            rows = []
            bound_calls = self._bound_model_calls(state, query.run_id, cutoff) if query.kind == "models" else set()
            for row in self._evidence_rows(state, query):
                owner = row.get("owner", {})
                belongs = row.get("run_id") == query.run_id or owner == {"kind": "run", "id": query.run_id}
                if query.kind == "dependencies":
                    artifact = state["artifacts"].get(row["artifact_id"], {})
                    belongs = artifact.get("owner") == {"kind": "run", "id": query.run_id}
                if not belongs or not self._read_match(query, row):
                    continue
                seq = row.get("commit_seq", row.get("source_commit_seq", row.get("seq", 0) if query.kind == "commits" else 0))
                if seq > cutoff or row.get("sim_time_us", 0) < query.start_us or query.end_us is not None and row.get("sim_time_us", 0) > query.end_us:
                    continue
                if query.kind == "models" and query.through_commit_seq is not None and row["id"] not in bound_calls:
                    continue
                if query.kind == "events" and row["seq"] > boundary.event_seq:
                    continue
                if query.kind == "links" and any(state["events"][row[field]]["commit_seq"] > cutoff for field in ("source_event_id", "target_event_id")):
                    continue
                item = dict(row)
                if query.kind == "models":
                    item["committed"] = row["id"] in bound_calls
                if query.kind == "artifacts":
                    item = {k: v for k, v in item.items() if k not in {"blob_id", "sha256"}}
                rows.append(item)
            rows.sort(key=lambda r: (r.get("sim_time_us", 0), r.get("phase", 0), r.get("seq", r.get("decision_index", 0)), r["id"]), reverse=query.descending)
            page = self._read_page(state, query, rows)
            from .references import unpack_rows
            if not compact:
                page.items = unpack_rows(state, TABLE.get(query.kind, query.kind), page.items, shared_payloads=shared_payloads)
            return page

    def query_lineage(self, query):
        self._researcher()
        query = LineageQuery.model_validate(query)
        with self._transaction() as state:
            self._check_view(state, query.view, query.run_id)
            edges = list(self._read_rows(state, "run_lineage"))
            frontier, seen, result = {query.run_id}, {query.run_id}, []
            origin, target = ("child_run_id", "parent_run_id") if query.direction == "ancestors" else ("parent_run_id", "child_run_id")
            for depth in range(query.depth):
                found = sorted((e for e in edges if e[origin] in frontier and e[target] not in seen), key=lambda e: e["id"])
                result.extend({**e, "depth": depth + 1} for e in found)
                frontier = {e[target] for e in found}
                seen |= frontier
                if len(seen) > self.config.query.max_graph_nodes:
                    raise InvalidQuery("Graph exceeds configured node budget")
                if not frontier:
                    break
            page = self._read_page(state, query, result)
            page.high_water = sum(e[origin] in frontier and e[target] not in seen for e in edges)
            return page

    def get_metric_definitions(self, ids):
        self._researcher()
        if len(ids) > self.config.query.max_page_size:
            raise InvalidQuery("Too many metric definitions")
        with self._transaction() as state:
            if any(id not in state["metric_definitions"] for id in ids):
                raise NotFound("Metric definition not found")
            return [deepcopy(state["metric_definitions"][id]) for id in ids]

    def read_view_artifact(self, artifact_id, view, *, purpose="inspection"):
        self._researcher()
        view = ReadView.model_validate(view)
        with self._transaction() as state:
            self._check_view(state, view)
            row = self._artifact(state, artifact_id)
            if row["owner"]["kind"] != "run" or row["owner"]["id"] not in view.runs:
                raise AccessDenied("Artifact is outside the selected runs")
            if purpose not in {"inspection", "series"}:
                raise InvalidQuery("Unknown artifact read purpose")
            limit = self.config.query.max_series_source_bytes if purpose == "series" else self.config.query.max_artifact_bytes
            if row["size_bytes"] > limit:
                raise InvalidQuery(f"Recorded artifact is {row['size_bytes']:,} bytes; {purpose} read limit is {limit:,} bytes")
        content = self.read_artifact(artifact_id)
        with self._transaction() as state:
            self._check_view(state, view)
        return content
