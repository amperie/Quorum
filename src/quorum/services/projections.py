"""Versioned compact read models; raw events remain the authoritative evidence."""
import marshal
from functools import lru_cache
from hashlib import sha256

from quorum.core.extensions import load_plugin
from quorum.storage.models import canonical, digest

NAME = "explorer.projection.v1.json"
MAX_BYTES = 8 * 1024 * 1024


def signature(scenario):
    from quorum.services.overview import compact_event
    return _signature(scenario, type(load_plugin(scenario)).event_summary, compact_event)


@lru_cache(maxsize=64)
def _signature(scenario, summary, compact):
    return digest([1, load_plugin(scenario).provenance(), [sha256(marshal.dumps(f.__code__)).hexdigest() for f in (summary, compact)]])


class ProjectionBuilder:
    def __init__(self, run):
        self.run = run
        self.plugin = load_plugin(run["config_json"]["scenario"])
        self.rows, self.rounds, self.publications = [], [], {}
        self.size = 0
        self.sequence = 0
        self.enabled = True

    def append(self, events, commit_seq):
        if not self.enabled:
            return
        for event in events:
            self.append_row({**event.model_dump(mode="json"), "run_id": self.run["id"],
                "source_run_id": self.run["id"], "inherited": False,
                "commit_seq": commit_seq, "seq": self.sequence + 1})
            if not self.enabled:
                break

    def append_row(self, row):
        from quorum.services.overview import compact_event
        if not self.enabled:
            return
        self.sequence = row["seq"]
        compact = compact_event(row, self.run["config_json"], self.plugin, self.publications)
        self.rows.append(compact)
        self.size += len(canonical(compact)) + 1
        if row["type"] == "core.round_metrics":
            metric = {key: row[key] for key in ("id", "run_id", "commit_seq", "seq", "sim_time_us", "payload_json")}
            self.rounds.append(metric)
            self.size += len(canonical(metric)) + 1
        # Reserve room for the fixed envelope, rather than discarding half the budget.
        if self.size > MAX_BYTES - 2048:
            self.enabled = False
            self.rows.clear()
            self.rounds.clear()
            self.publications.clear()

    def finish(self, commit_seq, commit_hash):
        if not self.enabled:
            return None
        return canonical({"version": signature(self.run["config_json"]["scenario"]),
            "run_id": self.run["id"], "commit_seq": commit_seq, "commit_hash": commit_hash,
            "event_seq": self.sequence, "rows": self.rows, "round_events": self.rounds})


def read_projection(inspector, run_id, view):
    # Branch delivery summaries may depend on publications in ancestors.
    if len(inspector.segments(run_id, view)) != 1:
        return None
    matches = inspector.rows("artifacts", run_id, view, filters={"logical_name": NAME})
    if len(matches) != 1:
        return None
    if matches[0].get("size_bytes", 0) > inspector.limits["max_artifact_bytes"]:
        return None
    saved = inspector.json_artifact(matches[0]["id"], view)
    if not isinstance(saved, dict) or not isinstance(saved.get("rows"), list) or not isinstance(saved.get("round_events"), list):
        return None
    run = inspector.explorer.run(run_id, view)["data"]
    boundary = view.runs[run_id]
    # A projection is optional, and its interpretation is not trustworthy
    # when the recorded scenario's provider is absent. Fall back to bounded
    # authoritative event records rather than blocking navigation or evidence.
    try:
        expected_signature = signature(run["config_json"]["scenario"])
    except (ValueError, KeyError):
        return None
    if (saved.get("version") != expected_signature
            or saved.get("run_id") != run_id
            or saved.get("commit_seq") != boundary.commit_seq
            or saved.get("commit_hash") != boundary.commit_hash
            or saved.get("event_seq") != boundary.event_seq):
        return None
    return saved
