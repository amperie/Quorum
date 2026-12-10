"""Process durable archive jobs separately from recording recovery and HTTP."""
import logging
from threading import Event, Thread

from quorum.storage.base import StorageBackend


class ArchiveJobs:
    def __init__(self, storage: StorageBackend) -> None:
        self.storage, self.stopped = storage, Event()
        self.thread = Thread(target=self.work, name="quorum-archive-materialization", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def work(self) -> None:
        while not self.stopped.is_set():
            try:
                self.storage.process_archive_jobs(limit=1)
            except Exception:
                logging.getLogger(__name__).exception("Archive queue will retry")
            if self.stopped.wait(5):
                return

    def close(self) -> None:
        self.stopped.set()
        if self.thread.is_alive():
            self.thread.join()
