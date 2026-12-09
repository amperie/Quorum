-- Explicit indexed ownership; legacy bytes are moved by the storage backfill.
ALTER TABLE blobs ADD COLUMN experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED;
ALTER TABLE blobs ADD COLUMN owner_prefix text GENERATED ALWAYS AS (data->>'owner_prefix') STORED;
CREATE INDEX blobs_owner_digest ON blobs (owner_prefix, sha256, state);
CREATE INDEX blobs_experiment ON blobs (experiment_id);
ALTER TABLE artifacts ADD COLUMN storage_experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED;
CREATE INDEX artifacts_storage_experiment ON artifacts (storage_experiment_id);
ALTER TABLE record_payloads ADD COLUMN experiment_id uuid GENERATED ALWAYS AS ((data->>'experiment_id')::uuid) STORED;
CREATE INDEX record_payloads_experiment ON record_payloads (experiment_id);

DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['run_commits','events','event_links','model_calls','checkpoints',
        'state_records','metric_results','analysis_runs','commit_artifacts','commit_model_calls'] LOOP
        EXECUTE format('ALTER TABLE %I ADD COLUMN experiment_id uuid GENERATED ALWAYS AS ((data->>''experiment_id'')::uuid) STORED', name);
        EXECUTE format('CREATE INDEX %I ON %I (experiment_id)', name || '_experiment', name);
    END LOOP;
END;
$$;

ALTER TABLE record_payload_links ADD COLUMN experiment_id uuid;
CREATE INDEX record_payload_links_experiment ON record_payload_links (experiment_id);

CREATE OR REPLACE FUNCTION quorum_record_links() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE payload jsonb; experiment uuid;
BEGIN
    experiment := (NEW.data->>'experiment_id')::uuid;
    IF TG_OP <> 'INSERT' THEN
        WITH removed AS (
            DELETE FROM record_payload_links WHERE owner_table=TG_TABLE_NAME AND owner_id=OLD.id RETURNING target_id
        ) INSERT INTO record_gc_candidates SELECT DISTINCT target_id FROM removed ON CONFLICT DO NOTHING;
    END IF;
    IF TG_TABLE_NAME='record_payloads' THEN
        payload := NEW.data->'payload';
    ELSIF NEW.data->>'record_encoding'='1' THEN
        payload := CASE TG_TABLE_NAME WHEN 'events' THEN NEW.data->'payload_json' ELSE NEW.data->'record_json' END;
    END IF;
    INSERT INTO record_payload_links (owner_table,owner_id,target_id,experiment_id)
        SELECT TG_TABLE_NAME,NEW.id,ref,experiment FROM quorum_record_refs(payload) ref ON CONFLICT DO NOTHING;
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION quorum_delete_record_links() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NULLIF(current_setting('quorum.deleting_experiments',true),'') IS NOT NULL
       AND NOT EXISTS (SELECT 1 FROM deleted_records WHERE COALESCE(data->>'experiment_id','') <> ALL(
            string_to_array(current_setting('quorum.deleting_experiments',true),','))) THEN
        RETURN NULL;
    END IF;
    WITH removed AS (
        DELETE FROM record_payload_links links USING deleted_records records
        WHERE links.owner_table=TG_TABLE_NAME AND links.owner_id=records.id RETURNING links.target_id
    ) INSERT INTO record_gc_candidates SELECT DISTINCT target_id FROM removed ON CONFLICT DO NOTHING;
    RETURN NULL;
END;
$$;

DROP TRIGGER artifact_cleanup ON artifacts;
CREATE TRIGGER artifact_cleanup AFTER DELETE ON artifacts FOR EACH ROW
WHEN (NOT (COALESCE(OLD.data->>'experiment_id','') = ANY(string_to_array(
    COALESCE(NULLIF(current_setting('quorum.deleting_experiments',true),''),'__none__'),','))))
EXECUTE FUNCTION queue_unreferenced_blob();

CREATE FUNCTION quorum_run_ownership() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE experiment uuid;
BEGIN
    SELECT experiment_id INTO STRICT experiment FROM runs WHERE id=(NEW.data->>'run_id')::uuid;
    IF NEW.data ? 'experiment_id' AND (NEW.data->>'experiment_id')::uuid IS DISTINCT FROM experiment THEN
        RAISE EXCEPTION 'Run record experiment ownership mismatch' USING ERRCODE='23514';
    END IF;
    NEW.data := NEW.data || jsonb_build_object('experiment_id',experiment::text);
    RETURN NEW;
END;
$$;
DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['run_commits','events','event_links','model_calls','checkpoints',
        'state_records','metric_results','analysis_runs','commit_artifacts','commit_model_calls'] LOOP
        EXECUTE format('CREATE TRIGGER run_ownership BEFORE INSERT OR UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION quorum_run_ownership()',name);
    END LOOP;
END;
$$;

CREATE FUNCTION quorum_record_ownership() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target_experiment uuid;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM record_payload_links WHERE owner_table=NEW.owner_table
        AND owner_id=NEW.owner_id AND target_id=NEW.target_id) THEN RETURN NULL; END IF;
    SELECT experiment_id INTO STRICT target_experiment FROM record_payloads WHERE id=NEW.target_id;
    IF target_experiment IS NOT NULL AND NEW.experiment_id IS DISTINCT FROM target_experiment THEN
        RAISE EXCEPTION 'Cross-experiment record reference' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER record_ownership AFTER INSERT OR UPDATE ON record_payload_links
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION quorum_record_ownership();

-- Backfill after all DDL so deferred FK events cannot block index/trigger creation.
DO $$
DECLARE name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['run_commits','events','event_links','model_calls','checkpoints',
        'state_records','metric_results','analysis_runs','commit_artifacts','commit_model_calls'] LOOP
        EXECUTE format('UPDATE %I t SET data=t.data || jsonb_build_object(''experiment_id'',r.experiment_id::text) FROM runs r WHERE t.run_id=r.id', name);
    END LOOP;
END;
$$;
UPDATE record_payload_links l SET experiment_id=p.experiment_id FROM record_payloads p
    WHERE l.owner_table='record_payloads' AND l.owner_id=p.id;
