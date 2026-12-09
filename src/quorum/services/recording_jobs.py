"""Reconcile local orphaned recordings outside HTTP requests."""
import logging
from threading import Event, Thread

from quorum.storage.base import StorageBackend


class RecordingJobs:
    def __init__(self, storage: StorageBackend, interval: float = 15) -> None:
        self.storage, self.interval = storage, interval
        self.stopped = Event()
        self.thread = Thread(target=self._work, name="quorum-recording-recovery", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def _work(self) -> None:
        while not self.stopped.is_set():
            try:
                self.storage.recover_recordings(limit=8)
            except Exception:
                logging.getLogger(__name__).exception("Recording recovery will retry")
            if self.stopped.wait(self.interval):
                break

    def close(self) -> None:
        self.stopped.set()
        if self.thread.is_alive():
            self.thread.join()
