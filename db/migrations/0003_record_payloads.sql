-- Immutable codec records are shared by commits, event indexes and runs.
CREATE TABLE record_payloads (
    id uuid PRIMARY KEY,
    data jsonb NOT NULL CHECK (jsonb_typeof(data) = 'object'),
    CHECK (data->>'id' = id::text)
);
