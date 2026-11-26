-- The runner creates the configured schema and migration ledger first.
-- Its transaction-local search_path points at that schema.
CREATE TABLE store_metadata (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    store_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    schema_version integer NOT NULL CHECK (schema_version > 0),
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO store_metadata (schema_version) VALUES (1);
