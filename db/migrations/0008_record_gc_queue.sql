-- Deletion queues only the records whose incoming edges were removed. Reclaim
-- them after publication, in short transactions rather than a store-wide sweep.
CREATE TABLE record_gc_candidates (id uuid PRIMARY KEY);

CREATE OR REPLACE FUNCTION quorum_delete_record_links() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    WITH removed AS (
        DELETE FROM record_payload_links links USING deleted_records records
        WHERE links.owner_table = TG_TABLE_NAME AND links.owner_id = records.id
        RETURNING links.target_id
    )
    INSERT INTO record_gc_candidates SELECT DISTINCT target_id FROM removed
        ON CONFLICT DO NOTHING;
    RETURN NULL;
END;
$$;
