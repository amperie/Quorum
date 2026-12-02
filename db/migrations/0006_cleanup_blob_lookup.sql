-- Artifact deletion checks for an existing cleanup job once per blob.
-- Without this index a bulk deletion repeatedly scans the growing job table.
CREATE INDEX object_jobs_pending_blob ON object_jobs (blob_id) WHERE state <> 'succeeded';
