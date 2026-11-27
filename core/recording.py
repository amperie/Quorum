"""Storage adapter: persistence must succeed before candidate state is published."""

from .storage.models import CommitBatch
from .storage.models import Event
from .codec import digest
from uuid import UUID, uuid5


class RecordingAdapter:
    def __init__(self, backend, run_id, state=None):
        self.backend = backend
        self.run_id = run_id
        self.state = state

    def commit(self, batch: CommitBatch, candidate_state, *, key):
        if batch.run_id != self.run_id:
            raise ValueError("Commit belongs to a different run")
        receipt = self.backend.commit_transition(batch, key=key)
        if receipt.state != "succeeded":
            raise ValueError("Transition has no successful durable receipt")
        self.state = candidate_state
        return receipt


class EngineRecorder:
    """Translate engine records once; retries reuse the identical storage request."""

    def __init__(self, backend, run_id):
        self.adapter = RecordingAdapter(backend, run_id)
        self.revision, self.previous_hash = 1, None
        self.prepared = None

    def write(self, candidate, record, calls):
        fingerprint = digest([candidate, record, calls])
        if self.prepared is None:
            events = [Event(id=str(uuid5(UUID(self.adapter.run_id), f"event:{record['seq']}:{index}")),
                            sim_time_us=candidate["time_us"], phase=candidate["phase"], type=event["kind"],
                            payload_json=event["payload"], actor_id=event["actor_id"], access_class=event["access"])
                      for index, event in enumerate(record["events"])]
            batch = CommitBatch(run_id=self.adapter.run_id, seq=record["seq"], previous_hash=self.previous_hash,
                                expected_revision=self.revision, sim_time_us=candidate["time_us"], phase=candidate["phase"],
                                state_hash=record["state_hash"], record_json=record, events=events, model_call_ids=calls)
            self.prepared = (fingerprint, batch)
        if self.prepared[0] != fingerprint:
            raise ValueError("Cannot replace an unacknowledged transition")
        receipt = self.adapter.commit(self.prepared[1], candidate,
                                      key=f"engine:{self.adapter.run_id}:{record['seq']}")
        if receipt.state != "succeeded":
            raise ValueError("Transition has no successful durable receipt")
        self.revision, self.previous_hash = receipt.result["revision"], receipt.result["record_hash"]
        self.prepared = None
