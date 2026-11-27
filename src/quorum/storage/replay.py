"""Recorded-input replay; no provider integration or storage-layout knowledge."""

from quorum.storage.base import StorageBackend
from quorum.storage.errors import IntegrityError
from quorum.storage.models import canonical_commit_hash


class ReplayAdapter:
    def __init__(self, storage: StorageBackend):
        self.storage = storage

    def replay(self, run_id, initial_state, transition, hash_state):
        """transition(state, commit, recorded_calls) must be deterministic domain code."""
        records = self.storage.read_commits(run_id)
        calls = {call["id"]: call for call in self.storage.read_model_calls(run_id)}
        state, previous = initial_state, None
        for seq, record in enumerate(records, 1):
            if record["seq"] != seq or record["previous_hash"] != previous or canonical_commit_hash(record) != record["record_hash"]:
                raise IntegrityError("Replay commit chain is incomplete")
            selected = []
            for id in record["model_call_ids"]:
                if id not in calls:
                    raise IntegrityError("Recorded model input is missing")
                call = dict(calls[id])
                call["request"] = self.storage.read_artifact(call["request_artifact_id"])
                call["response"] = self.storage.read_artifact(call["response_artifact_id"]) if call["response_artifact_id"] else None
                selected.append(call)
            state = transition(state, record, selected)
            if hash_state(state) != record["state_hash"]:
                raise IntegrityError(f"Replay state mismatch at commit {seq}")
            previous = record["record_hash"]
        return state
