"""Critical read models; immutable evidence remains independently archived."""
from copy import deepcopy
from uuid import UUID, uuid5

from .errors import Conflict, InvalidQuery, NotFound
from .models import digest
from .selection import select

ANALYSIS_TABLES = ("analysis_publications", "analysis_records", "analysis_contents", "metric_samples", "archive_jobs")


def identity(run_id, value):
    return str(uuid5(UUID(run_id), digest(value)))


class AnalysisStorage:
    def _register_archive_boundaries(self, state, commits, metrics):
        # SQL keeps a foreign-key target independent of materialized journal rows.
        # File storage checks the portable graph before entering this transaction.
        table = state["runs"]
        if hasattr(table, "conn"):
            needed = {(m["run_id"], m["source_commit_seq"]) for m in metrics.values() if m.get("source_commit_seq")}
            for row in commits.values():
                if (row["run_id"], row["seq"]) in needed:
                    table.conn.execute("SELECT record_commit_boundary(%s,%s,%s)",
                        (row["run_id"], row["seq"], row["record_hash"]))

    def request_archive_materialization(self, run_id):
        from .archive_jobs import enqueue
        return enqueue(self, run_id)

    def process_archive_jobs(self, limit=1):
        from .archive_jobs import process
        return process(self, limit)

    def archive_job(self, run_id):
        self._researcher()
        with self._transaction() as state:
            self._run(state, run_id)
            return deepcopy(state["archive_jobs"].get(run_id))

    def publish_bundle(self, path, *, key, materialize=None):
        from .archive import publish_bundle
        return publish_bundle(self, path, key, materialize=materialize)

    def materialize_archive(self, run_id):
        from .archive import materialize_archive
        return materialize_archive(self, run_id)

    def publication_policy(self):
        return self.config.recording.publication

    def read_analysis_content(self, run_id, key):
        from .analysis_content import read_content
        return read_content(self, run_id, key)

    def metric_description(self, run_id, metric_key):
        self._researcher()
        with self._transaction() as state:
            self._run(state, run_id)
            coverage = state["analysis_publications"].get(run_id)
            if not coverage or coverage["critical"] != "available":
                return None
            key = identity(run_id, ["core", "1", "metric_definition", metric_key, coverage["source_commit_seq"]])
            row = state["analysis_records"].get(key)
            return deepcopy(row["payload"]) if row else None

    def query_metric_samples(self, run_id, metric_key, *, metric_version="1", participant=None,
                             start_us=0, end_us=None, points=500, exact=False, source_commit_seq=None):
        from .metric_queries import reduce_samples, sql_samples

        self._researcher()
        if (type(points) is not int or not 2 <= points <= self.config.query.max_points
                or type(start_us) is not int or start_us < 0
                or end_us is not None and (type(end_us) is not int or end_us < start_us)):
            raise InvalidQuery("Invalid metric range or point budget")
        with self._transaction() as state:
            self._run(state, run_id)
            coverage = state["analysis_publications"].get(run_id)
            if not coverage or coverage["critical"] != "available":
                raise NotFound("Critical analysis has not been published")
            boundary = coverage["source_commit_seq"] if source_commit_seq is None else source_commit_seq
            if type(boundary) is not int or not 0 <= boundary <= coverage["source_commit_seq"]:
                raise InvalidQuery("Metric boundary is outside published coverage")
            table = state["metric_samples"]
            if hasattr(table, "analysis_page"):
                rows, count = sql_samples(table, run_id, metric_key, metric_version, participant,
                    start_us, end_us, points, exact, boundary)
            else:
                rows = sorted((r for r in select(state, "metric_samples", {"run_id": {run_id},
                    "metric_key": {metric_key}, "metric_version": {metric_version}, "participant": {participant}})
                    if r["time_us"] >= start_us and (end_us is None or r["time_us"] <= end_us)
                    and r["source_commit_seq"] <= boundary), key=lambda r: (r["time_us"], r["id"]))
                rows, count = reduce_samples(rows, points, exact)
            return dict(items=deepcopy(rows), original_count=count, returned_count=len(rows),
                method="none" if count == len(rows) else "bucket-endpoints-extrema-and-significant", coverage=deepcopy(coverage))

    def analysis_publication(self, run_id):
        self._researcher()
        with self._transaction() as state:
            self._run(state, run_id)
            return deepcopy(state["analysis_publications"].get(run_id))

    def publish_analysis(self, run_id, document, *, archive_id=None, history="materialized", ready=True):
        """Atomically publish a validated projection; the service supplies domain meaning."""
        from pydantic import ValidationError

        from quorum.core.analysis import AnalysisDocument, PublicationCoverage

        from .analysis_content import publish_contents

        self._researcher()
        try:
            validated = AnalysisDocument.model_validate(document)
        except ValidationError as exc:
            raise InvalidQuery("Invalid critical analysis document") from exc
        document = validated.model_dump()
        if document["run_id"] != run_id:
            raise InvalidQuery("Analysis document identity or version differs")
        records, samples = validated.records, validated.metrics
        boundary = document["source_commit_seq"]
        if any(r.source_commit_seq > boundary for r in (*records, *samples)):
            raise InvalidQuery("Analysis evidence exceeds its published boundary")
        coverage = PublicationCoverage(source_commit_seq=boundary,
            source_commit_hash=document["source_commit_hash"], critical="available" if ready else "pending",
            archive="verified" if archive_id else "pending", history=history)
        fingerprint = digest(document)
        run = self.get_run(run_id)
        if (boundary, document["source_commit_hash"]) != (run["last_commit_seq"], run["last_commit_hash"]):
            raise Conflict("Analysis source boundary differs from run")
        existing = self.analysis_publication(run_id)
        if existing and existing["fingerprint"] != fingerprint:
            raise Conflict("Analysis publication differs")
        if archive_id:
            archive = self.get_artifact(archive_id)
            if archive.owner.kind != "run" or archive.owner.id != run_id or archive.kind != "run_archive":
                raise InvalidQuery("Archive must be a verified archive artifact owned by this run")
        content_rows = publish_contents(self, run, validated.contents)
        with self._import_transaction("analysis:" + run_id) as state:
            run = self._run(state, run_id)
            if (boundary, document["source_commit_hash"]) != (run["last_commit_seq"], run["last_commit_hash"]):
                raise Conflict("Analysis source boundary differs from run")
            existing = state["analysis_publications"].get(run_id)
            if existing and existing["fingerprint"] != fingerprint:
                raise Conflict("Analysis publication is immutable at this boundary")
            if existing:
                if existing["critical"] == "available":
                    coverage = coverage.model_copy(update={"critical": "available"})
                if archive_id and existing.get("archive_id") not in (None, archive_id):
                    raise Conflict("Analysis archive identity differs")
                if existing["history"] == "materialized":
                    coverage = coverage.model_copy(update={"history": "materialized"})
                archive_id = archive_id or existing.get("archive_id")
                if archive_id:
                    coverage = coverage.model_copy(update={"archive": "verified"})
            tables = {"analysis_records": {}, "metric_samples": {}, "analysis_contents": content_rows}
            for r in records:
                row = r.model_dump()
                key = identity(run_id, [r.namespace, r.version, r.kind, r.entity_id, r.source_commit_seq])
                if key in tables["analysis_records"]:
                    raise InvalidQuery("Duplicate analysis record identity")
                tables["analysis_records"][key] = {**row, "id": key, "run_id": run_id, "experiment_id": run["experiment_id"]}
            for s in samples:
                row = s.model_dump()
                key = identity(run_id, [s.metric_key, s.metric_version, s.participant, s.time_us, s.source_commit_seq])
                if key in tables["metric_samples"]:
                    raise InvalidQuery("Duplicate metric sample identity")
                tables["metric_samples"][key] = {**row, "id": key, "run_id": run_id, "experiment_id": run["experiment_id"]}
            for table, rows in tables.items():
                target = state[table]
                if hasattr(target, "import_rows"):
                    target.import_rows(rows, lambda a, b: a == b)
                else:
                    for key, row in rows.items():
                        if key in target and target[key] != row:
                            raise Conflict("Analysis identity conflict")
                        target[key] = row
            state["analysis_publications"][run_id] = dict(id=run_id, run_id=run_id,
                experiment_id=run["experiment_id"], fingerprint=fingerprint, archive_id=archive_id,
                **coverage.model_dump())
        return self.analysis_publication(run_id)

    def query_analysis(self, run_id, *, namespace=None, kind=None, actor_id=None, space_id=None, event_type=None,
                       publication_authors=None, excluded_authors=None, publication_stages=None,
                       start_us=0, end_us=None, after=None, limit=100):
        self._researcher()
        if (type(limit) is not int or type(start_us) is not int or not 1 <= limit <= 1000
                or start_us < 0 or end_us is not None and (type(end_us) is not int or end_us < start_us)):
            raise InvalidQuery("Invalid analysis range or page size")
        if after is not None:
            try:
                if len(after) != 2 or type(after[0]) is not int or after[0] < 0:
                    raise ValueError
                UUID(after[1])
            except (TypeError, ValueError, AttributeError, KeyError, IndexError) as exc:
                raise InvalidQuery("Invalid analysis cursor") from exc
        filters = {"namespace": namespace, "kind": kind, "actor_id": actor_id, "space_id": space_id}
        if event_type is not None:
            filters["event_type"] = event_type
        for key, value in (("publication_authors", publication_authors), ("excluded_authors", excluded_authors), ("publication_stages", publication_stages)):
            if value is not None:
                filters[key] = value
        return self._analysis_page("analysis_records", run_id, filters, start_us, end_us, after, limit)

    def _analysis_page(self, table, run_id, filters, start_us, end_us, after, limit):
        with self._transaction() as state:
            self._run(state, run_id)
            coverage = state["analysis_publications"].get(run_id)
            if not coverage or coverage["critical"] != "available":
                raise NotFound("Critical analysis has not been published")
            criteria = {"run_id": {run_id}, **{k: set(v) if isinstance(v, tuple) else {v} for k, v in filters.items() if v is not None}}
            target = state[table]
            if hasattr(target, "analysis_page"):
                rows = target.analysis_page(criteria, start_us, end_us, after, limit + 1)
            else:
                event_types = criteria.pop("event_type", None)
                authors = criteria.pop("publication_authors", None)
                excluded = criteria.pop("excluded_authors", set())
                stages = criteria.pop("publication_stages", None)
                rows = sorted((r for r in select(state, table, criteria)
                    if (event_types is None or r["payload"].get("type") in event_types)
                    if (authors is None or (r["payload"].get("origin") or r["payload"].get("sender_id")) in authors)
                    if (r["payload"].get("origin") or r["payload"].get("sender_id")) not in excluded
                    if stages is None or r["payload"].get("stage") in stages
                    if r["time_us"] >= start_us and (end_us is None or r["time_us"] <= end_us)
                    and (after is None or (r["time_us"], r["id"]) > tuple(after))),
                    key=lambda r: (r["time_us"], r["id"]))[:limit + 1]
            page = rows[:limit]
            return dict(items=deepcopy(page), coverage=deepcopy(coverage),
                next_cursor=[page[-1]["time_us"], page[-1]["id"]] if len(rows) > limit else None)
