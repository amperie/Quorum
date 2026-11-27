"""Storage adapter: persistence must succeed before candidate state is published."""

from .storage.models import CommitBatch


class RecordingAdapter:
    def __init__(self, backend, run_id, state=None):
        self.backend = backend
        self.run_id = run_id
        self.state = state

    def commit(self, batch: CommitBatch, candidate_state, *, key):
        if batch.run_id != self.run_id:
            raise ValueError("Commit belongs to a different run")
        receipt = self.backend.commit_transition(batch, key=key)
        self.state = candidate_state
        return receipt
