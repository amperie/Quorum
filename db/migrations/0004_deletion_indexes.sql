-- Relational dependency lookups and shared-record garbage collection.
CREATE INDEX analysis_runs_run ON analysis_runs (run_id);
CREATE INDEX artifacts_owner ON artifacts ((data #>> '{owner,kind}'), (data #>> '{owner,id}'));
CREATE INDEX analysis_runs_analysis ON analysis_runs (analysis_id);
CREATE INDEX checkpoints_run ON checkpoints (run_id);
CREATE INDEX state_records_run ON state_records (run_id);
CREATE INDEX commit_artifacts_run ON commit_artifacts (run_id);
CREATE INDEX commit_model_calls_run ON commit_model_calls (run_id);
CREATE INDEX dependency_source ON artifact_dependencies (artifact_id);
CREATE INDEX events_payload_artifact ON events (payload_artifact_id) WHERE payload_artifact_id IS NOT NULL;
CREATE INDEX models_request_artifact ON model_calls (request_artifact_id);
CREATE INDEX models_response_artifact ON model_calls (response_artifact_id);
CREATE INDEX checkpoints_manifest_artifact ON checkpoints (manifest_artifact_id);
CREATE INDEX states_artifact ON state_records (artifact_id);
CREATE INDEX metrics_series_artifact ON metric_results (series_artifact_id) WHERE series_artifact_id IS NOT NULL;
CREATE INDEX commit_artifacts_artifact ON commit_artifacts (artifact_id);
CREATE INDEX event_links_run ON event_links (run_id);
CREATE INDEX upload_intents_blob_state ON upload_intents (blob_id, state);
CREATE INDEX upload_intents_owner ON upload_intents ((data #>> '{spec,owner,id}'), state);
CREATE INDEX object_jobs_operation_state ON object_jobs (operation_id, state);
CREATE INDEX operations_kind_state ON operations (kind, state);

CREATE TABLE record_payload_links (
    owner_table text NOT NULL,
    owner_id uuid NOT NULL,
    target_id uuid NOT NULL,
    PRIMARY KEY (owner_table, owner_id, target_id)
);
CREATE INDEX record_payload_links_target ON record_payload_links (target_id);

CREATE FUNCTION quorum_record_refs(value jsonb) RETURNS SETOF uuid
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE child jsonb;
BEGIN
    IF jsonb_typeof(value) = 'object' THEN
        IF value ? '$quorum_record' AND value = jsonb_build_object('$quorum_record', value->'$quorum_record') THEN
            RETURN NEXT (value->>'$quorum_record')::uuid;
        ELSE
            IF value ? '$quorum_literal' AND value = jsonb_build_object('$quorum_literal', value->'$quorum_literal') THEN
                value := value->'$quorum_literal';
            END IF;
            FOR child IN SELECT v FROM jsonb_each(value) AS items(k, v) LOOP
                RETURN QUERY SELECT * FROM quorum_record_refs(child);
            END LOOP;
        END IF;
    ELSIF jsonb_typeof(value) = 'array' THEN
        FOR child IN SELECT * FROM jsonb_array_elements(value) LOOP
            RETURN QUERY SELECT * FROM quorum_record_refs(child);
        END LOOP;
    END IF;
END;
$$;

CREATE FUNCTION quorum_record_links() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE payload jsonb;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        DELETE FROM record_payload_links WHERE owner_table = TG_TABLE_NAME AND owner_id = OLD.id;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        IF TG_TABLE_NAME = 'record_payloads' THEN
            payload := NEW.data->'payload';
        ELSIF NEW.data->>'record_encoding' = '1' THEN
            payload := CASE TG_TABLE_NAME WHEN 'events' THEN NEW.data->'payload_json' ELSE NEW.data->'record_json' END;
        END IF;
        INSERT INTO record_payload_links
            SELECT TG_TABLE_NAME, NEW.id, ref FROM quorum_record_refs(payload) AS ref
            ON CONFLICT DO NOTHING;
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER events_record_links AFTER INSERT OR UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION quorum_record_links();
CREATE TRIGGER commits_record_links AFTER INSERT OR UPDATE OR DELETE ON run_commits
    FOR EACH ROW EXECUTE FUNCTION quorum_record_links();
CREATE TRIGGER payload_record_links AFTER INSERT OR UPDATE OR DELETE ON record_payloads
    FOR EACH ROW EXECUTE FUNCTION quorum_record_links();

INSERT INTO record_payload_links
    SELECT 'events', id, ref FROM events CROSS JOIN LATERAL quorum_record_refs(data->'payload_json') AS ref
    WHERE data->>'record_encoding' = '1' ON CONFLICT DO NOTHING;
INSERT INTO record_payload_links
    SELECT 'run_commits', id, ref FROM run_commits CROSS JOIN LATERAL quorum_record_refs(data->'record_json') AS ref
    WHERE data->>'record_encoding' = '1' ON CONFLICT DO NOTHING;
INSERT INTO record_payload_links
    SELECT 'record_payloads', id, ref FROM record_payloads CROSS JOIN LATERAL quorum_record_refs(data->'payload') AS ref
    ON CONFLICT DO NOTHING;
