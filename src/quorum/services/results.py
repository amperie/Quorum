"""Application-facing operations. No backend selection, SQL, paths, or object keys."""

from quorum.storage.base import StorageBackend
from quorum.storage.errors import Conflict
from quorum.storage.models import EventQuery, RunQuery


class ResultsService:
    def __init__(self, storage: StorageBackend, expected_store_id=None):
        self.storage = storage
        if expected_store_id is not None and storage.health()["store_id"] != expected_store_id:
            raise Conflict("Runner and UI are connected to different stores")

    def runs(self, **query):
        return self.storage.list_runs(RunQuery(**query))

    def inspect(self, run_id):
        return {"run": self.storage.get_run(run_id), "lineage": self.storage.get_lineage(run_id),
                "checkpoints": self.storage.list_checkpoints(run_id), "metrics": self.storage.read_metrics(run_id)}

    def events(self, run_id, **query):
        return self.storage.read_events(EventQuery(run_id=run_id, **query))

    def download(self, artifact_id):
        artifact = self.storage.get_artifact(artifact_id)
        return {"media_type": artifact.media_type, "size_bytes": artifact.size_bytes,
                "content": self.storage.read_artifact(artifact_id)}

    def delete(self, run_id, *, key, subtree=False):
        return self.storage.delete_run(run_id, key=key, subtree=subtree)


class MaintenanceService:
    def __init__(self, storage: StorageBackend):
        self.storage = storage

    def tick(self):
        return self.storage.reconcile()
