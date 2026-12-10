"""Small relational selections shared by file and SQL deletion paths."""


def value(row, field):
    for part in field.split("."):
        row = row.get(part) if isinstance(row, dict) else None
    return row


def matches(row, criteria, exclude):
    return (all(value(row, key) in values for key, values in criteria.items())
            and all(value(row, key) not in values for key, values in exclude.items()))


def select(state, table, criteria, *, exclude=None, fields=None):
    criteria = {key: set(values) for key, values in criteria.items()}
    exclude = {key: set(values) for key, values in (exclude or {}).items()}
    rows = state[table]
    if hasattr(rows, "select"):
        return rows.select(criteria, exclude or {}, fields)
    return [{key: value(row, key) for key in fields} if fields else row
            for row in rows.values() if matches(row, criteria, exclude or {})]


def remove(state, table, criteria):
    rows = state[table]
    ids = [row["id"] for row in select(state, table, criteria, fields=("id",))]
    if hasattr(rows, "remove_ids"):
        rows.remove_ids(ids)
    else:
        for key in ids:
            del rows[key]


RECORD_ARTIFACTS = {"events": ("payload_artifact_id",),
    "model_calls": ("request_artifact_id", "response_artifact_id"),
    "checkpoints": ("manifest_artifact_id",), "state_records": ("artifact_id",),
    "metric_results": ("series_artifact_id",), "commit_artifacts": ("artifact_id",)}
RUN_TABLES = ("run_commits", "events", "event_links", "model_calls", "checkpoints",
              "state_records", "metric_results", "analysis_runs", "commit_artifacts", "commit_model_calls",
              "analysis_publications", "analysis_records", "analysis_contents", "metric_samples", "archive_jobs")


def record_blockers(state, runs, artifacts):
    return {f"record:{table}:{row['id']}" for table, fields in RECORD_ARTIFACTS.items()
            for field in fields for row in select(state, table, {field: artifacts},
                exclude={"run_id": runs}, fields=("id",))}
