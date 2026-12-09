-- Keep insert/update reference extraction; delete edges once per SQL batch.
CREATE FUNCTION quorum_delete_record_links() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM record_payload_links links USING deleted_records removed
        WHERE links.owner_table = TG_TABLE_NAME AND links.owner_id = removed.id;
    RETURN NULL;
END;
$$;

DROP TRIGGER events_record_links ON events;
DROP TRIGGER commits_record_links ON run_commits;
DROP TRIGGER payload_record_links ON record_payloads;

CREATE TRIGGER events_record_links AFTER INSERT OR UPDATE ON events
    FOR EACH ROW EXECUTE FUNCTION quorum_record_links();
CREATE TRIGGER commits_record_links AFTER INSERT OR UPDATE ON run_commits
    FOR EACH ROW EXECUTE FUNCTION quorum_record_links();
CREATE TRIGGER payload_record_links AFTER INSERT OR UPDATE ON record_payloads
    FOR EACH ROW EXECUTE FUNCTION quorum_record_links();

CREATE TRIGGER events_delete_record_links AFTER DELETE ON events
    REFERENCING OLD TABLE AS deleted_records
    FOR EACH STATEMENT EXECUTE FUNCTION quorum_delete_record_links();
CREATE TRIGGER commits_delete_record_links AFTER DELETE ON run_commits
    REFERENCING OLD TABLE AS deleted_records
    FOR EACH STATEMENT EXECUTE FUNCTION quorum_delete_record_links();
CREATE TRIGGER payload_delete_record_links AFTER DELETE ON record_payloads
    REFERENCING OLD TABLE AS deleted_records
    FOR EACH STATEMENT EXECUTE FUNCTION quorum_delete_record_links();
