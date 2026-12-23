"""Page evidence in PostgreSQL without materializing whole JSONB histories."""
import base64
import json
from uuid import UUID

from .errors import InvalidQuery
from .explorer import FILTERS, TABLE
from .models import Page, canonical
from .queries import DiscoveryQuery, EvidenceQuery
from .references import unpack_rows


class PostgresExplorerReads:
    def discover(self, query):
        query = DiscoveryQuery.model_validate(query)
        if (query.kind != "runs" or not query.compact or query.search
                or set(query.filters) - {"experiment_id", "arm", "status"}):
            return super().discover(query)
        self._researcher()
        with self._transaction() as state:
            offset, prefix = self._page_offset(state, query)
            conn = self._read_table(state, "runs").conn
            # Filter and page before decoding run configuration or reading metrics.
            conditions = ["r.status <> 'deleting'"]
            for field in query.filters:
                conditions.append(f"r.{field}::text = %s")
            direction = "DESC" if query.descending else "ASC"
            statement = ("SELECT r.data, p.data, e.data - 'config_json' FROM runs r "
                         "JOIN episodes p ON p.id=r.episode_id JOIN experiments e ON e.id=r.experiment_id "
                         "WHERE " + " AND ".join(conditions) +
                         f" ORDER BY r.{query.sort} {direction}, r.id {direction} LIMIT %s OFFSET %s")
            rows = conn.execute(statement, (*query.filters.values(), query.limit + 1, offset)).fetchall()
            items = [{**experiment, **episode, **run, "experiment_name": experiment["name"], "summary_metrics": []}
                     for run, episode, experiment in rows[:query.limit]]
            if items and query.metric_keys:
                indexed = {r["id"]: r for r in items}
                for (metric,) in conn.execute("SELECT data FROM metric_results WHERE run_id=ANY(%s::uuid[]) "
                                               "AND metric_key=ANY(%s)", (list(indexed), query.metric_keys)):
                    indexed[metric["run_id"]]["summary_metrics"].append(metric)
            cursor = base64.urlsafe_b64encode(canonical([*prefix, offset + query.limit])).decode() if len(rows) > query.limit else None
            return Page(items=items, next_cursor=cursor)

    def query_evidence(self, query, *, shared_payloads=False, compact=False):
        from psycopg import sql
        from psycopg.types.json import Jsonb

        self._researcher()
        query = EvidenceQuery.model_validate(query)
        if set(query.filters) - FILTERS[query.kind]:
            raise InvalidQuery("Unknown filter")
        if query.kind in {"models", "artifacts", "links", "dependencies", "metrics"} and (query.start_us or query.end_us is not None):
            raise InvalidQuery("This evidence has no direct simulation timestamp; use a commit boundary")
        with self._transaction() as state:
            self._check_view(state, query.view, query.run_id)
            # Keep old offset cursors readable while issuing seek cursors for new pages.
            anchor = None
            page_query = query
            if query.cursor:
                try:
                    token = json.loads(base64.urlsafe_b64decode(query.cursor))
                    if isinstance(token, list) and len(token) == 5:
                        anchor = token[4]
                        if (not isinstance(anchor, list) or len(anchor) != 4
                                or any(type(v) is not int or not 0 <= v < 2**63 for v in anchor[:3]) or not isinstance(anchor[3], str)):
                            raise ValueError()
                        if str(UUID(anchor[3])) != anchor[3]:
                            raise ValueError()
                        page_query = query.model_copy(update={"cursor": base64.urlsafe_b64encode(canonical(token[:4])).decode()})
                except (ValueError, TypeError, UnicodeError):
                    raise InvalidQuery("Invalid cursor") from None
            offset, prefix = self._page_offset(state, page_query)
            if offset > self.config.query.max_scan_records:
                raise InvalidQuery("Cursor exceeds configured scan budget")
            table = self._read_table(state, TABLE.get(query.kind, query.kind))
            boundary = query.view.runs[query.run_id]
            cutoff = min(boundary.commit_seq, query.through_commit_seq if query.through_commit_seq is not None else boundary.commit_seq)
            time = "COALESCE((t.data->>'sim_time_us')::bigint,0)"
            phase = "COALESCE((t.data->>'phase')::bigint,0)"
            sequence = "COALESCE((t.data->>'seq')::bigint,(t.data->>'decision_index')::bigint,0)"
            commit = "COALESCE((t.data->>'commit_seq')::bigint,(t.data->>'source_commit_seq')::bigint,"
            commit += "(t.data->>'seq')::bigint,0)" if query.kind == "commits" else "0)"
            if query.kind == "events":
                # These generated columns have the run/time and run/type indexes.
                # JSON casts bypass those indexes and repeatedly detoast payloads.
                time, phase, sequence, commit = "t.sim_time_us", "t.phase", "t.seq", "t.commit_seq"
            owner = "t.run_id=%s" if query.kind != "dependencies" else "EXISTS (SELECT 1 FROM artifacts a WHERE a.id=t.artifact_id AND a.run_id=%s)"
            indexed = {k: v for k, v in query.filters.items()
                       if query.kind == "events" and k in {"actor_id", "space_id", "type"}
                       or query.kind == "artifacts" and k == "logical_name"}
            residual = {k: v for k, v in query.filters.items() if k not in indexed}
            clauses, parameters = [owner, f"{commit}<=%s", f"{time}>=%s"], [query.run_id, cutoff, query.start_us]
            if residual:
                clauses.append("t.data @> %s")
                parameters.append(Jsonb(residual))
            for field, value in indexed.items():
                clauses.append(f"t.{field}=%s")
                parameters.append(value)
            if query.end_us is not None:
                clauses.append(f"{time}<=%s")
                parameters.append(query.end_us)
            if query.kind == "events":
                clauses.append("t.seq<=%s")
                parameters.append(boundary.event_seq)
            if query.kind == "links":
                clauses.append("NOT EXISTS (SELECT 1 FROM events e WHERE e.id IN (t.source_event_id,t.target_event_id) AND e.commit_seq>%s)")
                parameters.append(cutoff)
            binding = "NULL::bigint"
            if query.kind == "models":
                self._read_table(state, "commit_model_calls")
                binding = "(SELECT min(c.seq) FROM commit_model_calls b JOIN run_commits c ON c.id=b.commit_id WHERE b.model_call_id=t.id AND b.run_id=t.run_id)"
                if query.through_commit_seq is not None:
                    clauses.append(f"{binding}<=%s")
                    parameters.append(cutoff)
            if anchor is not None:
                operator = "<" if query.descending else ">"
                clauses.append(f"({time},{phase},{sequence},t.id){operator}(%s,%s,%s,%s)")
                parameters.extend(anchor)
            direction = "DESC" if query.descending else "ASC"
            order = ",".join(f"{field} {direction}" for field in (time, phase, sequence, "t.id"))
            statement = sql.SQL("SELECT t.data, " + binding + f", {time}, {phase}, {sequence}, t.id FROM {{}} t WHERE " + " AND ".join(clauses)
                                + " ORDER BY " + order + " LIMIT %s OFFSET %s").format(table.name)
            rows = table.conn.execute(statement, (*parameters, query.limit + 1, 0 if anchor is not None else offset)).fetchall()
            items = []
            for original, bound_at, *_ in rows[:query.limit]:
                item = dict(original)
                if query.kind == "models":
                    item["committed"] = bound_at is not None and bound_at <= cutoff
                if query.kind == "artifacts":
                    item = {key: value for key, value in item.items() if key not in {"blob_id", "sha256"}}
                items.append(item)
            cursor = base64.urlsafe_b64encode(canonical([*prefix, offset + query.limit, [*rows[query.limit - 1][2:5], str(rows[query.limit - 1][5])]])).decode() if len(rows) > query.limit else None
            return Page(items=items if compact else unpack_rows(state, TABLE.get(query.kind, query.kind), items, shared_payloads=shared_payloads), next_cursor=cursor)
