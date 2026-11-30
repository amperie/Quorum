"""Resume durable cleanup jobs outside HTTP requests, including after restart."""
import logging
from threading import Event, Thread
from typing import Any

from quorum.storage.base import StorageBackend


class DeletionJobs:
    def __init__(self, storage: StorageBackend) -> None:
        self.storage = storage
        self.stopped, self.wake = Event(), Event()
        self.thread = Thread(target=self._work, name="quorum-deletions", daemon=True)

    def start(self) -> None:
        self.thread.start()
        self.wake.set()

    def status(self, operation_id: str | None = None) -> dict[str, Any]:
        return {"data": self.storage.deletion_progress(operation_id)}

    def _work(self) -> None:
        while not self.stopped.is_set():
            self.wake.wait(1)
            self.wake.clear()
            if self.stopped.is_set():
                break
            try:
                self.storage.process_pending_operations(limit=8)
            except Exception:
                logging.getLogger(__name__).exception("Deletion cleanup will retry")

    def close(self) -> None:
        self.stopped.set()
        self.wake.set()
        if self.thread.is_alive():
            self.thread.join()
