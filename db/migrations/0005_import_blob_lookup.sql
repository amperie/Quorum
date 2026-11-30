-- Avoid scanning the blob inventory while reserving incoming bundle objects.
CREATE INDEX blobs_ready_hash ON blobs (sha256) WHERE state = 'ready';
