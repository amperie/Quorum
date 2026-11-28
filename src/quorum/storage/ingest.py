"""Build query tables in one isolated transaction after a raw run has closed."""

from contextlib import contextmanager

from .common import TransactionalBackend
from .errors import Conflict


class IngestProjection(TransactionalBackend):
    _recording_projection = True

    def __init__(self, backend, state, run_id):
        super().__init__(backend.config, backend.access)
        self.backend, self.state = backend, state
        self.run_id = run_id
        table = state["operations"]
        self.complete_operation_index = hasattr(table, "rows")
        self.operations = ({row["key"]: row["id"] for row in table.rows.values()}
                           if hasattr(table, "rows") else {})
        self.positions = {}

    def open(self):
        return self

    def close(self):
        pass

    @contextmanager
    def _transaction(self, write=False):
        # An exception aborts the enclosing publication transaction in its entirety.
        yield self.state

    def _find_operation(self, state, key):
        id = self.operations.get(key)
        if not id and self.complete_operation_index:
            return None
        return state["operations"][id] if id else self.backend._find_operation(state, key)

    def _mutation(self, kind, request, key, change):
        receipt = super()._mutation(kind, request, key, change)
        self.operations[key] = receipt.operation_id
        return receipt

    def _event_position(self, state, run_id):
        if run_id not in self.positions:
            self.positions[run_id] = self.backend._event_position(state, run_id)
        return self.positions[run_id]

    def _commit(self, state, run_id, seq):
        return self.backend._commit(state, run_id, seq)

    def commit_transition(self, batch, *, key):
        previous = self.state["runs"][batch.run_id]["last_commit_seq"]
        receipt = super().commit_transition(batch, key=key)
        if batch.seq > previous:
            seq, order = self.positions.get(batch.run_id, (0, (0, 0)))
            if batch.events:
                last = batch.events[-1]
                order = last.sim_time_us, last.phase
            self.positions[batch.run_id] = seq + len(batch.events), order
        return receipt

    def _write_blob(self, blob, content):
        # Caller holds the catalog lock. Publish bytes before catalog references.
        if blob["state"] == "reserved":
            # A failed ingestion can reuse its unpublished bytes on retry.
            blob["object_key"] = f"blobs/raw-{self.run_id}/{blob['sha256']}"
            self.state["blobs"][blob["id"]]["object_key"] = blob["object_key"]
        return self.backend._publish_recording_blob(blob, content)

    def _read_blob(self, blob):
        return self.backend._read_blob(blob)

    def _delete_blob(self, blob):
        raise Conflict("Recording ingestion cannot delete objects")
