"""Development helper for the initial relational projection migration (not runtime)."""

from pathlib import Path


def render():
    statements = ["-- Full validated records are JSONB; query and relationship columns are generated.\n"
                  "ALTER TABLE store_metadata ADD COLUMN revision bigint NOT NULL DEFAULT 0;"]
    fields = {
        "experiments": {"name": "text", "version": "text", "scenario": "text", "scenario_version": "text"},
        "episodes": {"experiment_id": "uuid", "episode_key": "text", "split": "text", "campaign_kind": "text", "template_id": "text"},
        "runs": {"experiment_id": "uuid", "episode_id": "uuid", "status": "text", "arm": "text", "name": "text", "created_at": "text", "config_hash": "text"},
        "run_lineage": {"child_run_id": "uuid", "parent_run_id": "uuid", "checkpoint_id": "uuid"},
        "run_commits": {"run_id": "uuid", "seq": "bigint", "operation_id": "uuid"},
        "events": {"run_id": "uuid", "seq": "bigint", "commit_seq": "bigint", "sim_time_us": "bigint", "phase": "integer", "actor_id": "text", "space_id": "text", "type": "text", "payload_artifact_id": "uuid"},
        "event_links": {"run_id": "uuid", "source_event_id": "uuid", "target_event_id": "uuid"},
        "model_calls": {"run_id": "uuid", "actor_id": "text", "decision_index": "bigint", "purpose": "text", "attempt": "integer", "request_artifact_id": "uuid", "response_artifact_id": "uuid"},
        "checkpoints": {"run_id": "uuid", "commit_seq": "bigint", "manifest_artifact_id": "uuid"},
        "state_records": {"run_id": "uuid", "commit_seq": "bigint", "artifact_id": "uuid", "base_state_id": "uuid"},
        "metric_definitions": {"namespace": "text", "name": "text", "version": "text", "code_hash": "text"},
        "metric_results": {"run_id": "uuid", "definition_id": "uuid", "metric_key": "text", "source_commit_seq": "bigint", "series_artifact_id": "uuid"},
        "analyses": {"name": "text"},
        "analysis_runs": {"analysis_id": "uuid", "run_id": "uuid", "commit_id": "uuid"},
        "blobs": {"state": "text", "sha256": "text", "object_key": "text"},
        "artifacts": {"blob_id": "uuid", "logical_name": "text"},
        "artifact_dependencies": {"artifact_id": "uuid", "required_artifact_id": "uuid"},
        "operations": {"key": "text", "kind": "text", "state": "text"},
        "upload_intents": {"operation_id": "uuid", "blob_id": "uuid", "state": "text"},
        "object_jobs": {"operation_id": "uuid", "blob_id": "uuid", "state": "text"},
        "commit_artifacts": {"run_id": "uuid", "commit_id": "uuid", "artifact_id": "uuid"},
        "commit_model_calls": {"run_id": "uuid", "commit_id": "uuid", "model_call_id": "uuid"},
    }
    for table, columns in fields.items():
        parts = ["id uuid PRIMARY KEY", "data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object')",
                 "CHECK (data->>'id' = id::text)"]
        for name, type in columns.items():
            parts.append(f'"{name}" {type} GENERATED ALWAYS AS ((data->>\'{name}\')::{type}) STORED')
        if table == "artifacts":
            for kind in ("run", "experiment", "analysis"):
                parts.append(f"{kind}_id uuid GENERATED ALWAYS AS (CASE WHEN data->'owner'->>'kind' = '{kind}' THEN (data->'owner'->>'id')::uuid END) STORED")
            parts.append("CHECK (num_nonnulls(run_id, experiment_id, analysis_id) = 1)")
        statements.append(f"CREATE TABLE {table} (\n    " + ",\n    ".join(parts) + "\n);")
    unique = {
        "experiments": [("name", "version")], "episodes": [("experiment_id", "episode_key"), ("id", "experiment_id")],
        "run_commits": [("run_id", "seq"), ("operation_id",)], "events": [("run_id", "seq"), ("run_id", "id")],
        "model_calls": [("run_id", "actor_id", "decision_index", "purpose", "attempt"), ("run_id", "id")],
        "checkpoints": [("id", "run_id")], "artifacts": [("run_id", "id"), ("run_id", "logical_name"), ("experiment_id", "logical_name"), ("analysis_id", "logical_name")],
        "metric_definitions": [("namespace", "name", "version", "code_hash")], "metric_results": [("run_id", "metric_key")],
        "run_lineage": [("child_run_id",)], "blobs": [("object_key",)], "operations": [("key",)],
    }
    for table, groups in unique.items():
        for group in groups:
            statements.append(f'ALTER TABLE {table} ADD UNIQUE (' + ", ".join(f'"{c}"' for c in group) + ");")
    refs = []
    def fk(table, columns, target, keys="id"):
        refs.append(f"ALTER TABLE {table} ADD FOREIGN KEY ({columns}) REFERENCES {target} ({keys}) DEFERRABLE INITIALLY DEFERRED;")
    fk("episodes", "experiment_id", "experiments")
    fk("runs", "experiment_id", "experiments")
    fk("runs", "episode_id, experiment_id", "episodes", "id, experiment_id")
    for table, columns in fields.items():
        if table not in {"runs", "episodes"} and "run_id" in columns:
            fk(table, "run_id", "runs")
    for kind in ("run", "experiment", "analysis"):
        fk("artifacts", f"{kind}_id", {"run": "runs", "experiment": "experiments", "analysis": "analyses"}[kind])
    fk("artifacts", "blob_id", "blobs")
    for field in ("child_run_id", "parent_run_id"):
        fk("run_lineage", field, "runs")
    fk("run_lineage", "checkpoint_id, parent_run_id", "checkpoints", "id, run_id")
    fk("run_commits", "operation_id", "operations")
    for table, field in [("events", "commit_seq"), ("checkpoints", "commit_seq"), ("state_records", "commit_seq"), ("metric_results", "source_commit_seq")]:
        fk(table, f"run_id, {field}", "run_commits", "run_id, seq")
    for table, columns in fields.items():
        for column in columns:
            if column.endswith("artifact_id"):
                if table == "artifact_dependencies":
                    fk(table, column, "artifacts")
                else:
                    fk(table, f"run_id, {column}", "artifacts", "run_id, id")
    for field in ("source_event_id", "target_event_id"):
        fk("event_links", f"run_id, {field}", "events", "run_id, id")
    fk("state_records", "base_state_id", "state_records")
    fk("metric_results", "definition_id", "metric_definitions")
    fk("analysis_runs", "analysis_id", "analyses")
    for table in ("analysis_runs", "commit_artifacts", "commit_model_calls"):
        fk(table, "commit_id", "run_commits")
    fk("commit_model_calls", "run_id, model_call_id", "model_calls", "run_id, id")
    for table in ("upload_intents", "object_jobs"):
        fk(table, "operation_id", "operations")
        fk(table, "blob_id", "blobs")
    statements.extend(refs)
    statements.extend([
        "CREATE INDEX runs_filter ON runs (experiment_id, status, created_at, id);",
        "CREATE INDEX runs_episode ON runs (episode_id, arm);",
        "CREATE INDEX events_time ON events (run_id, sim_time_us, phase, seq);",
        "CREATE INDEX events_type ON events (run_id, type, seq);",
        "CREATE INDEX lineage_parent ON run_lineage (parent_run_id);",
        "CREATE INDEX artifacts_blob ON artifacts (blob_id);",
        "CREATE INDEX dependency_target ON artifact_dependencies (required_artifact_id);",
        "CREATE INDEX cleanup_state ON object_jobs (state);",
    ])
    statements.append("""-- Safety net: even administrative reference deletion retains durable cleanup intent.
CREATE FUNCTION queue_unreferenced_blob() RETURNS trigger LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE operation uuid; job uuid;
BEGIN
    PERFORM 1 FROM blobs WHERE id = OLD.blob_id FOR UPDATE;
    IF NOT EXISTS (SELECT 1 FROM artifacts WHERE blob_id = OLD.blob_id)
       AND NOT EXISTS (SELECT 1 FROM object_jobs WHERE blob_id = OLD.blob_id AND state <> 'succeeded') THEN
        operation := gen_random_uuid(); job := gen_random_uuid();
        UPDATE blobs SET data = jsonb_set(data, '{state}', '"delete_pending"') WHERE id = OLD.blob_id;
        INSERT INTO operations (id, data) VALUES (operation, jsonb_build_object(
            'id', operation::text, 'key', 'cleanup:' || operation::text, 'kind', 'maintenance_delete',
            'state', 'pending', 'request_hash', '', 'result', '{}'::jsonb));
        INSERT INTO object_jobs (id, data) VALUES (job, jsonb_build_object(
            'id', job::text, 'operation_id', operation::text, 'blob_id', OLD.blob_id::text,
            'state', 'pending', 'attempts', 0, 'next_attempt_at', 0, 'last_error', NULL));
    END IF;
    RETURN OLD;
END;
$$;
CREATE TRIGGER artifact_cleanup AFTER DELETE ON artifacts FOR EACH ROW EXECUTE FUNCTION queue_unreferenced_blob();""")
    return "\n\n".join(statements) + "\n"


if __name__ == "__main__":
    Path("db/migrations/0002_storage_records.sql").write_text(render(), encoding="utf-8", newline="\n")
