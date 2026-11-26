-- Full validated records are JSONB; query and relationship columns are generated.
ALTER TABLE store_metadata ADD COLUMN revision bigint NOT NULL DEFAULT 0;

CREATE TABLE experiments (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "name" text GENERATED ALWAYS AS ((data->>'name')::text) STORED,
    "version" text GENERATED ALWAYS AS ((data->>'version')::text) STORED,
    "scenario" text GENERATED ALWAYS AS ((data->>'scenario')::text) STORED,
    "scenario_version" text GENERATED ALWAYS AS ((data->>'scenario_version')::text) STORED
);

CREATE TABLE episodes (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "experiment_id" uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED,
    "episode_key" text GENERATED ALWAYS AS ((data->>'episode_key')::text) STORED,
    "split" text GENERATED ALWAYS AS ((data->>'split')::text) STORED,
    "campaign_kind" text GENERATED ALWAYS AS ((data->>'campaign_kind')::text) STORED,
    "template_id" text GENERATED ALWAYS AS ((data->>'template_id')::text) STORED
);

CREATE TABLE runs (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "experiment_id" uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED,
    "episode_id" uuid GENERATED ALWAYS AS ((data->>'episode_id')::uuid) STORED,
    "status" text GENERATED ALWAYS AS ((data->>'status')::text) STORED,
    "arm" text GENERATED ALWAYS AS ((data->>'arm')::text) STORED,
    "name" text GENERATED ALWAYS AS ((data->>'name')::text) STORED,
    "created_at" text GENERATED ALWAYS AS ((data->>'created_at')::text) STORED,
    "config_hash" text GENERATED ALWAYS AS ((data->>'config_hash')::text) STORED
);

CREATE TABLE run_lineage (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "child_run_id" uuid GENERATED ALWAYS AS ((data->>'child_run_id')::uuid) STORED,
    "parent_run_id" uuid GENERATED ALWAYS AS ((data->>'parent_run_id')::uuid) STORED,
    "checkpoint_id" uuid GENERATED ALWAYS AS ((data->>'checkpoint_id')::uuid) STORED
);

CREATE TABLE run_commits (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "seq" bigint GENERATED ALWAYS AS ((data->>'seq')::bigint) STORED,
    "operation_id" uuid GENERATED ALWAYS AS ((data->>'operation_id')::uuid) STORED
);

CREATE TABLE events (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "seq" bigint GENERATED ALWAYS AS ((data->>'seq')::bigint) STORED,
    "commit_seq" bigint GENERATED ALWAYS AS ((data->>'commit_seq')::bigint) STORED,
    "sim_time_us" bigint GENERATED ALWAYS AS ((data->>'sim_time_us')::bigint) STORED,
    "phase" integer GENERATED ALWAYS AS ((data->>'phase')::integer) STORED,
    "actor_id" text GENERATED ALWAYS AS ((data->>'actor_id')::text) STORED,
    "space_id" text GENERATED ALWAYS AS ((data->>'space_id')::text) STORED,
    "type" text GENERATED ALWAYS AS ((data->>'type')::text) STORED,
    "payload_artifact_id" uuid GENERATED ALWAYS AS ((data->>'payload_artifact_id')::uuid) STORED
);

CREATE TABLE event_links (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "source_event_id" uuid GENERATED ALWAYS AS ((data->>'source_event_id')::uuid) STORED,
    "target_event_id" uuid GENERATED ALWAYS AS ((data->>'target_event_id')::uuid) STORED
);

CREATE TABLE model_calls (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "actor_id" text GENERATED ALWAYS AS ((data->>'actor_id')::text) STORED,
    "decision_index" bigint GENERATED ALWAYS AS ((data->>'decision_index')::bigint) STORED,
    "purpose" text GENERATED ALWAYS AS ((data->>'purpose')::text) STORED,
    "attempt" integer GENERATED ALWAYS AS ((data->>'attempt')::integer) STORED,
    "request_artifact_id" uuid GENERATED ALWAYS AS ((data->>'request_artifact_id')::uuid) STORED,
    "response_artifact_id" uuid GENERATED ALWAYS AS ((data->>'response_artifact_id')::uuid) STORED
);

CREATE TABLE checkpoints (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "commit_seq" bigint GENERATED ALWAYS AS ((data->>'commit_seq')::bigint) STORED,
    "manifest_artifact_id" uuid GENERATED ALWAYS AS ((data->>'manifest_artifact_id')::uuid) STORED
);

CREATE TABLE state_records (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "commit_seq" bigint GENERATED ALWAYS AS ((data->>'commit_seq')::bigint) STORED,
    "artifact_id" uuid GENERATED ALWAYS AS ((data->>'artifact_id')::uuid) STORED,
    "base_state_id" uuid GENERATED ALWAYS AS ((data->>'base_state_id')::uuid) STORED
);

CREATE TABLE metric_definitions (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "namespace" text GENERATED ALWAYS AS ((data->>'namespace')::text) STORED,
    "name" text GENERATED ALWAYS AS ((data->>'name')::text) STORED,
    "version" text GENERATED ALWAYS AS ((data->>'version')::text) STORED,
    "code_hash" text GENERATED ALWAYS AS ((data->>'code_hash')::text) STORED
);

CREATE TABLE metric_results (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "definition_id" uuid GENERATED ALWAYS AS ((data->>'definition_id')::uuid) STORED,
    "metric_key" text GENERATED ALWAYS AS ((data->>'metric_key')::text) STORED,
    "source_commit_seq" bigint GENERATED ALWAYS AS ((data->>'source_commit_seq')::bigint) STORED,
    "series_artifact_id" uuid GENERATED ALWAYS AS ((data->>'series_artifact_id')::uuid) STORED
);

CREATE TABLE analyses (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "name" text GENERATED ALWAYS AS ((data->>'name')::text) STORED
);

CREATE TABLE analysis_runs (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "analysis_id" uuid GENERATED ALWAYS AS ((data->>'analysis_id')::uuid) STORED,
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "commit_id" uuid GENERATED ALWAYS AS ((data->>'commit_id')::uuid) STORED
);

CREATE TABLE blobs (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "state" text GENERATED ALWAYS AS ((data->>'state')::text) STORED,
    "sha256" text GENERATED ALWAYS AS ((data->>'sha256')::text) STORED,
    "object_key" text GENERATED ALWAYS AS ((data->>'object_key')::text) STORED
);

CREATE TABLE artifacts (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "blob_id" uuid GENERATED ALWAYS AS ((data->>'blob_id')::uuid) STORED,
    "logical_name" text GENERATED ALWAYS AS ((data->>'logical_name')::text) STORED,
    run_id uuid GENERATED ALWAYS AS (CASE WHEN data->'owner'->>'kind' = 'run' THEN (data->'owner'->>'id')::uuid END) STORED,
    experiment_id uuid GENERATED ALWAYS AS (CASE WHEN data->'owner'->>'kind' = 'experiment' THEN (data->'owner'->>'id')::uuid END) STORED,
    analysis_id uuid GENERATED ALWAYS AS (CASE WHEN data->'owner'->>'kind' = 'analysis' THEN (data->'owner'->>'id')::uuid END) STORED,
    CHECK (num_nonnulls(run_id, experiment_id, analysis_id) = 1)
);

CREATE TABLE artifact_dependencies (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "artifact_id" uuid GENERATED ALWAYS AS ((data->>'artifact_id')::uuid) STORED,
    "required_artifact_id" uuid GENERATED ALWAYS AS ((data->>'required_artifact_id')::uuid) STORED
);

CREATE TABLE operations (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "key" text GENERATED ALWAYS AS ((data->>'key')::text) STORED,
    "kind" text GENERATED ALWAYS AS ((data->>'kind')::text) STORED,
    "state" text GENERATED ALWAYS AS ((data->>'state')::text) STORED
);

CREATE TABLE upload_intents (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "operation_id" uuid GENERATED ALWAYS AS ((data->>'operation_id')::uuid) STORED,
    "blob_id" uuid GENERATED ALWAYS AS ((data->>'blob_id')::uuid) STORED,
    "state" text GENERATED ALWAYS AS ((data->>'state')::text) STORED
);

CREATE TABLE object_jobs (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "operation_id" uuid GENERATED ALWAYS AS ((data->>'operation_id')::uuid) STORED,
    "blob_id" uuid GENERATED ALWAYS AS ((data->>'blob_id')::uuid) STORED,
    "state" text GENERATED ALWAYS AS ((data->>'state')::text) STORED
);

CREATE TABLE commit_artifacts (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "commit_id" uuid GENERATED ALWAYS AS ((data->>'commit_id')::uuid) STORED,
    "artifact_id" uuid GENERATED ALWAYS AS ((data->>'artifact_id')::uuid) STORED
);

CREATE TABLE commit_model_calls (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text),
    "run_id" uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED,
    "commit_id" uuid GENERATED ALWAYS AS ((data->>'commit_id')::uuid) STORED,
    "model_call_id" uuid GENERATED ALWAYS AS ((data->>'model_call_id')::uuid) STORED
);

ALTER TABLE experiments ADD UNIQUE ("name", "version");

ALTER TABLE episodes ADD UNIQUE ("experiment_id", "episode_key");

ALTER TABLE episodes ADD UNIQUE ("id", "experiment_id");

ALTER TABLE run_commits ADD UNIQUE ("run_id", "seq");

ALTER TABLE run_commits ADD UNIQUE ("operation_id");

ALTER TABLE events ADD UNIQUE ("run_id", "seq");

ALTER TABLE events ADD UNIQUE ("run_id", "id");

ALTER TABLE model_calls ADD UNIQUE ("run_id", "actor_id", "decision_index", "purpose", "attempt");

ALTER TABLE model_calls ADD UNIQUE ("run_id", "id");

ALTER TABLE checkpoints ADD UNIQUE ("id", "run_id");

ALTER TABLE artifacts ADD UNIQUE ("run_id", "id");

ALTER TABLE artifacts ADD UNIQUE ("run_id", "logical_name");

ALTER TABLE artifacts ADD UNIQUE ("experiment_id", "logical_name");

ALTER TABLE artifacts ADD UNIQUE ("analysis_id", "logical_name");

ALTER TABLE metric_definitions ADD UNIQUE ("namespace", "name", "version", "code_hash");

ALTER TABLE metric_results ADD UNIQUE ("run_id", "metric_key");

ALTER TABLE run_lineage ADD UNIQUE ("child_run_id");

ALTER TABLE blobs ADD UNIQUE ("object_key");

ALTER TABLE operations ADD UNIQUE ("key");

ALTER TABLE episodes ADD FOREIGN KEY (experiment_id) REFERENCES experiments (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE runs ADD FOREIGN KEY (experiment_id) REFERENCES experiments (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE runs ADD FOREIGN KEY (episode_id, experiment_id) REFERENCES episodes (id, experiment_id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE run_commits ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE events ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE event_links ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE model_calls ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE checkpoints ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE state_records ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE metric_results ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE analysis_runs ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE commit_artifacts ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE commit_model_calls ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE artifacts ADD FOREIGN KEY (run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE artifacts ADD FOREIGN KEY (experiment_id) REFERENCES experiments (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE artifacts ADD FOREIGN KEY (analysis_id) REFERENCES analyses (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE artifacts ADD FOREIGN KEY (blob_id) REFERENCES blobs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE run_lineage ADD FOREIGN KEY (child_run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE run_lineage ADD FOREIGN KEY (parent_run_id) REFERENCES runs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE run_lineage ADD FOREIGN KEY (checkpoint_id, parent_run_id) REFERENCES checkpoints (id, run_id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE run_commits ADD FOREIGN KEY (operation_id) REFERENCES operations (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE events ADD FOREIGN KEY (run_id, commit_seq) REFERENCES run_commits (run_id, seq) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE checkpoints ADD FOREIGN KEY (run_id, commit_seq) REFERENCES run_commits (run_id, seq) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE state_records ADD FOREIGN KEY (run_id, commit_seq) REFERENCES run_commits (run_id, seq) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE metric_results ADD FOREIGN KEY (run_id, source_commit_seq) REFERENCES run_commits (run_id, seq) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE events ADD FOREIGN KEY (run_id, payload_artifact_id) REFERENCES artifacts (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE model_calls ADD FOREIGN KEY (run_id, request_artifact_id) REFERENCES artifacts (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE model_calls ADD FOREIGN KEY (run_id, response_artifact_id) REFERENCES artifacts (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE checkpoints ADD FOREIGN KEY (run_id, manifest_artifact_id) REFERENCES artifacts (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE state_records ADD FOREIGN KEY (run_id, artifact_id) REFERENCES artifacts (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE metric_results ADD FOREIGN KEY (run_id, series_artifact_id) REFERENCES artifacts (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE artifact_dependencies ADD FOREIGN KEY (artifact_id) REFERENCES artifacts (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE artifact_dependencies ADD FOREIGN KEY (required_artifact_id) REFERENCES artifacts (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE commit_artifacts ADD FOREIGN KEY (run_id, artifact_id) REFERENCES artifacts (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE event_links ADD FOREIGN KEY (run_id, source_event_id) REFERENCES events (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE event_links ADD FOREIGN KEY (run_id, target_event_id) REFERENCES events (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE state_records ADD FOREIGN KEY (base_state_id) REFERENCES state_records (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE metric_results ADD FOREIGN KEY (definition_id) REFERENCES metric_definitions (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE analysis_runs ADD FOREIGN KEY (analysis_id) REFERENCES analyses (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE analysis_runs ADD FOREIGN KEY (commit_id) REFERENCES run_commits (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE commit_artifacts ADD FOREIGN KEY (commit_id) REFERENCES run_commits (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE commit_model_calls ADD FOREIGN KEY (commit_id) REFERENCES run_commits (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE commit_model_calls ADD FOREIGN KEY (run_id, model_call_id) REFERENCES model_calls (run_id, id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE upload_intents ADD FOREIGN KEY (operation_id) REFERENCES operations (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE upload_intents ADD FOREIGN KEY (blob_id) REFERENCES blobs (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE object_jobs ADD FOREIGN KEY (operation_id) REFERENCES operations (id) DEFERRABLE INITIALLY DEFERRED;

ALTER TABLE object_jobs ADD FOREIGN KEY (blob_id) REFERENCES blobs (id) DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX runs_filter ON runs (experiment_id, status, created_at, id);

CREATE INDEX runs_episode ON runs (episode_id, arm);

CREATE INDEX events_time ON events (run_id, sim_time_us, phase, seq);

CREATE INDEX events_type ON events (run_id, type, seq);

CREATE INDEX lineage_parent ON run_lineage (parent_run_id);

CREATE INDEX artifacts_blob ON artifacts (blob_id);

CREATE INDEX dependency_target ON artifact_dependencies (required_artifact_id);

CREATE INDEX cleanup_state ON object_jobs (state);

-- Safety net: even administrative reference deletion retains durable cleanup intent.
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
CREATE TRIGGER artifact_cleanup AFTER DELETE ON artifacts FOR EACH ROW EXECUTE FUNCTION queue_unreferenced_blob();
