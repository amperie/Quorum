"""Bounded, temporary analysis exports; simulation evidence remains in storage."""
import logging
import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Lock
from time import monotonic
from typing import Any, BinaryIO
from uuid import uuid4

from quorum.services.analysis_bundle import AnalysisBundle
from quorum.services.explorer import ExplorerService
from quorum.storage.errors import Conflict, NotFound, StorageError, Unavailable


class AnalysisBundleJobs:
    ttl = 3600
    capacity = 2

    def __init__(self, explorer: ExplorerService, slot: BoundedSemaphore) -> None:
        self.explorer, self.slot = explorer, slot
        self.directory = TemporaryDirectory(prefix='quorum-analysis-')
        self.jobs: dict[str, Any] = {}
        self.lock, self.stopped = Lock(), Event()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='quorum-analysis')

    def _discard(self, identity):
        job = self.jobs.pop(identity)
        job['path'].unlink(missing_ok=True)

    def _expire(self):
        for identity, job in list(self.jobs.items()):
            if job['status'] != 'building' and not job['readers'] and monotonic() - job['updated'] > self.ttl:
                self._discard(identity)

    def _public(self, job):
        return {k: v for k, v in job.items() if k not in {'path', 'updated', 'readers'}}

    def start(self, experiment_id: str) -> dict[str, Any]:
        with self.lock:
            self._expire()
            if self.stopped.is_set():
                raise Unavailable('Server is shutting down')
            for job in self.jobs.values():
                if job['experiment_id'] == experiment_id and job['status'] == 'building':
                    return self._public(job)
            if not self.slot.acquire(blocking=False):
                raise Unavailable('Another analysis bundle is being prepared; retry shortly')
            identity = None
            try:
                self.explorer.storage.get_experiment(experiment_id)
                if len(self.jobs) >= self.capacity:
                    candidates = [j for j in self.jobs.values() if j['status'] != 'building' and not j['readers']]
                    if not candidates:
                        raise Unavailable('Prepared bundles are being downloaded; retry shortly')
                    self._discard(min(candidates, key=lambda j: j['updated'])['id'])
                identity = str(uuid4())
                job = dict(id=identity, experiment_id=experiment_id, status='building',
                    stage='Preparing snapshot', completed=0, total=None, percent=None,
                    bytes_processed=0, size_bytes=None, error=None, updated=monotonic(), readers=0,
                    path=Path(self.directory.name) / (identity + '.zip'))
                self.jobs[identity] = job
                self.executor.submit(self._build, identity)
                return self._public(job)
            except BaseException:
                if identity in self.jobs:
                    self._discard(identity)
                self.slot.release()
                raise

    def _build(self, identity):
        def progress(stage, completed, total):
            if self.stopped.is_set():
                raise Conflict('Bundle preparation stopped during server shutdown')
            with self.lock:
                job = self.jobs[identity]
                if stage is None:
                    job['bytes_processed'] = completed
                else:
                    job.update(stage=stage, completed=completed, total=total,
                               percent=round(100 * completed / total) if total else None)
        job = self.jobs[identity]
        try:
            with AnalysisBundle(self.explorer).build(job['experiment_id'], progress=progress) as source:
                progress('Saving prepared ZIP', 0, None)
                with job['path'].open('wb') as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
            with self.lock:
                job.update(status='ready', stage='Ready to download', percent=100,
                           size_bytes=job['path'].stat().st_size, updated=monotonic())
        except Exception as exc:
            logging.getLogger(__name__).exception('Analysis bundle preparation failed')
            job['path'].unlink(missing_ok=True)
            with self.lock:
                job.update(status='failed', stage='Preparation failed', percent=None,
                    error=str(exc) if isinstance(exc, StorageError) else 'Could not prepare the bundle; check server logs and retry.',
                    updated=monotonic())
        finally:
            self.slot.release()

    def status(self, experiment_id: str) -> dict[str, Any] | None:
        with self.lock:
            self._expire()
            jobs = [j for j in self.jobs.values() if j['experiment_id'] == experiment_id]
            return self._public(jobs[-1]) if jobs else None

    def download(self, experiment_id: str, identity: str) -> tuple[BinaryIO, Callable[[], None]]:
        with self.lock:
            self._expire()
            job = self.jobs.get(identity)
            if not job or job['experiment_id'] != experiment_id:
                raise NotFound('Prepared bundle expired or is unavailable; build it again')
            if job['status'] != 'ready':
                raise Conflict('Bundle is not ready to download')
            stream = job['path'].open('rb')
            job['readers'] += 1
            job['updated'] = monotonic()
        released = False
        def release():
            nonlocal released
            with self.lock:
                if not released:
                    released = True
                    stream.close()
                    job['readers'] -= 1
        return stream, release

    def close(self) -> None:
        with self.lock:
            self.stopped.set()
        self.executor.shutdown(wait=True)
        self.directory.cleanup()
