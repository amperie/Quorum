-- Critical read models are rebuildable; archive evidence remains immutable.
CREATE TABLE analysis_publications (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object' AND data->>'id' = id::text),
    run_id uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED REFERENCES runs(id),
    experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED REFERENCES experiments(id),
    time_us bigint GENERATED ALWAYS AS ((data->>'time_us')::bigint) STORED,
    namespace text GENERATED ALWAYS AS (data->>'namespace') STORED,
    kind text GENERATED ALWAYS AS (data->>'kind') STORED,
    actor_id text GENERATED ALWAYS AS (data->>'actor_id') STORED,
    metric_key text GENERATED ALWAYS AS (data->>'metric_key') STORED,
    metric_version text GENERATED ALWAYS AS (data->>'metric_version') STORED,
    participant text GENERATED ALWAYS AS (data->>'participant') STORED
);
CREATE INDEX analysis_publications_run_time ON analysis_publications(run_id, time_us, id);
CREATE INDEX analysis_publications_experiment ON analysis_publications(experiment_id);

CREATE TABLE analysis_records (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object' AND data->>'id' = id::text),
    run_id uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED REFERENCES runs(id),
    experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED REFERENCES experiments(id),
    time_us bigint GENERATED ALWAYS AS ((data->>'time_us')::bigint) STORED,
    namespace text GENERATED ALWAYS AS (data->>'namespace') STORED,
    kind text GENERATED ALWAYS AS (data->>'kind') STORED,
    actor_id text GENERATED ALWAYS AS (data->>'actor_id') STORED,
    metric_key text GENERATED ALWAYS AS (data->>'metric_key') STORED,
    metric_version text GENERATED ALWAYS AS (data->>'metric_version') STORED,
    participant text GENERATED ALWAYS AS (data->>'participant') STORED
);
CREATE INDEX analysis_records_run_time ON analysis_records(run_id, time_us, id);
CREATE INDEX analysis_records_experiment ON analysis_records(experiment_id);

CREATE TABLE analysis_contents (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object' AND data->>'id' = id::text),
    run_id uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED REFERENCES runs(id),
    experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED REFERENCES experiments(id),
    time_us bigint GENERATED ALWAYS AS ((data->>'time_us')::bigint) STORED,
    namespace text GENERATED ALWAYS AS (data->>'namespace') STORED,
    kind text GENERATED ALWAYS AS (data->>'kind') STORED,
    actor_id text GENERATED ALWAYS AS (data->>'actor_id') STORED,
    metric_key text GENERATED ALWAYS AS (data->>'metric_key') STORED,
    metric_version text GENERATED ALWAYS AS (data->>'metric_version') STORED,
    participant text GENERATED ALWAYS AS (data->>'participant') STORED
);
CREATE INDEX analysis_contents_run_time ON analysis_contents(run_id, time_us, id);
CREATE INDEX analysis_contents_experiment ON analysis_contents(experiment_id);

CREATE TABLE metric_samples (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object' AND data->>'id' = id::text),
    run_id uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED REFERENCES runs(id),
    experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED REFERENCES experiments(id),
    time_us bigint GENERATED ALWAYS AS ((data->>'time_us')::bigint) STORED,
    namespace text GENERATED ALWAYS AS (data->>'namespace') STORED,
    kind text GENERATED ALWAYS AS (data->>'kind') STORED,
    actor_id text GENERATED ALWAYS AS (data->>'actor_id') STORED,
    metric_key text GENERATED ALWAYS AS (data->>'metric_key') STORED,
    metric_version text GENERATED ALWAYS AS (data->>'metric_version') STORED,
    participant text GENERATED ALWAYS AS (data->>'participant') STORED
);
CREATE INDEX metric_samples_run_time ON metric_samples(run_id, time_us, id);
CREATE INDEX metric_samples_experiment ON metric_samples(experiment_id);

CREATE TABLE archive_jobs (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object' AND data->>'id' = id::text),
    run_id uuid GENERATED ALWAYS AS ((data->>'run_id')::uuid) STORED REFERENCES runs(id),
    experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED REFERENCES experiments(id),
    time_us bigint GENERATED ALWAYS AS ((data->>'time_us')::bigint) STORED,
    namespace text GENERATED ALWAYS AS (data->>'namespace') STORED,
    kind text GENERATED ALWAYS AS (data->>'kind') STORED,
    actor_id text GENERATED ALWAYS AS (data->>'actor_id') STORED,
    metric_key text GENERATED ALWAYS AS (data->>'metric_key') STORED,
    metric_version text GENERATED ALWAYS AS (data->>'metric_version') STORED,
    participant text GENERATED ALWAYS AS (data->>'participant') STORED
);
CREATE INDEX archive_jobs_run_time ON archive_jobs(run_id, time_us, id);
CREATE INDEX archive_jobs_experiment ON archive_jobs(experiment_id);

CREATE INDEX metric_samples_series ON metric_samples(run_id, metric_key, metric_version, participant, time_us, id);
CREATE INDEX analysis_records_activity ON analysis_records(run_id, namespace, actor_id, time_us, id);
CREATE INDEX analysis_records_kind_time ON analysis_records(run_id, kind, time_us, id);
CREATE INDEX analysis_records_kind_actor_time ON analysis_records(run_id, kind, actor_id, time_us, id);
CREATE INDEX archive_jobs_pending ON archive_jobs((data->>'status'), ((data->>'lease_until')::double precision));

-- A verified boundary is not a materialized journal record. Final metrics may
-- reference either retained archive evidence or fully materialized commits.
CREATE TABLE commit_boundaries (
    run_id uuid NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    seq bigint NOT NULL CHECK (seq > 0),
    record_hash text NOT NULL,
    PRIMARY KEY (run_id, seq)
);
INSERT INTO commit_boundaries SELECT run_id, seq, data->>'record_hash' FROM run_commits;

CREATE FUNCTION record_commit_boundary(bound_run uuid, bound_seq bigint, bound_hash text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO commit_boundaries VALUES (bound_run, bound_seq, bound_hash)
    ON CONFLICT (run_id, seq) DO UPDATE SET record_hash=EXCLUDED.record_hash
    WHERE commit_boundaries.record_hash=EXCLUDED.record_hash;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Commit boundary hash differs' USING ERRCODE='23514';
    END IF;
END;
$$;
CREATE FUNCTION materialized_commit_boundary() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM record_commit_boundary(NEW.run_id, NEW.seq, NEW.data->>'record_hash');
    RETURN NEW;
END;
$$;
CREATE TRIGGER materialized_commit_boundary AFTER INSERT OR UPDATE ON run_commits
FOR EACH ROW EXECUTE FUNCTION materialized_commit_boundary();
ALTER TABLE metric_results DROP CONSTRAINT metric_results_run_id_source_commit_seq_fkey;
ALTER TABLE metric_results ADD FOREIGN KEY (run_id, source_commit_seq)
REFERENCES commit_boundaries(run_id, seq) DEFERRABLE INITIALLY DEFERRED;

