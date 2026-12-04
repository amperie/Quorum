import time
from threading import BoundedSemaphore, Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from quorum.services.analysis_bundle import AnalysisBundle
from quorum.services.analysis_bundle_jobs import AnalysisBundleJobs
from quorum.services.explorer import ExplorerService
from quorum.storage.errors import Conflict, Unavailable
from quorum.storage.models import Experiment
from quorum.web.app import create_app
from tests.test_analysis_bundle import store as store
from tests.test_explorer_http import TOKEN


def finished(read):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job = read()
        if job['status'] != 'building':
            return job
        time.sleep(.02)
    pytest.fail('Bundle job did not finish')


def test_background_progress_download_reuse_and_auth(store, monkeypatch):
    experiment = Experiment(name='Background', scenario='toy')
    store.create_experiment(experiment, key=experiment.id)
    original = AnalysisBundle.build
    release, entered = Event(), Event()
    calls = []
    def delayed(self, identity, progress=None):
        calls.append(identity)
        progress('Collecting run evidence', 1, 2)
        entered.set()
        assert release.wait(10)
        return original(self, identity, progress=progress)
    monkeypatch.setattr(AnalysisBundle, 'build', delayed)
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url='http://127.0.0.1') as client:
        url = f'/api/v1/experiments/{experiment.id}/analysis-bundle'
        headers = {'Authorization': f'Bearer {TOKEN}'}
        assert client.post(url).status_code == client.get(url).status_code == 401
        job = client.post(url, headers=headers).json()['data']
        try:
            assert entered.wait(5)
            status = client.get(url, headers=headers).json()['data']
            assert status['percent'] == 50 and status['status'] == 'building'
            assert client.post(url, headers=headers).json()['data']['id'] == job['id']
            assert client.get(url + '.zip').status_code == 503
            assert client.get(url + '.zip?job_id=' + job['id']).status_code == 409
        finally:
            release.set()
        status = finished(lambda: client.get(url, headers=headers).json()['data'])
        assert status['status'] == 'ready'
        first = client.get(url + '.zip?job_id=' + job['id'])
        second = client.get(url + '.zip?job_id=' + job['id'])
        assert first.status_code == second.status_code == 200
        assert first.content == second.content and first.content.startswith(b'PK')
        assert len(first.content) == status['size_bytes'] == int(first.headers['content-length'])
        assert calls == [experiment.id]
        assert client.get(f'/api/v1/experiments/{uuid4()}/analysis-bundle.zip?job_id=' + job['id']).status_code == 404


def test_failed_jobs_retry_and_download_leases_survive_expiry(store, monkeypatch):
    experiment = Experiment(name='Retry', scenario='toy')
    store.create_experiment(experiment, key=experiment.id)
    jobs = AnalysisBundleJobs(ExplorerService(store), BoundedSemaphore(1))
    original = AnalysisBundle.build
    try:
        def fail(*args, **kwargs):
            raise Conflict('Source changed; retry')
        monkeypatch.setattr(AnalysisBundle, 'build', fail)
        jobs.start(experiment.id)
        failed = finished(lambda: jobs.status(experiment.id))
        assert failed['status'] == 'failed' and failed['error'] == 'Source changed; retry'
        monkeypatch.setattr(AnalysisBundle, 'build', original)
        jobs.start(experiment.id)
        ready = finished(lambda: jobs.status(experiment.id))
        stream, release = jobs.download(experiment.id, ready['id'])
        try:
            jobs.jobs[ready['id']]['updated'] -= jobs.ttl + 1
            assert jobs.status(experiment.id)['status'] == 'ready'
            assert stream.read(2) == b'PK'
            jobs.capacity = 1
            # Remove the failed entry; the leased file cannot be evicted.
            jobs._discard(failed['id'])
            with pytest.raises(Unavailable, match='downloaded'):
                jobs.start(experiment.id)
        finally:
            release()
            release()  # Both stream cleanup paths may run.
        assert jobs.status(experiment.id) is None
        jobs.start(experiment.id)
        assert finished(lambda: jobs.status(experiment.id))['status'] == 'ready'
    finally:
        jobs.close()
    assert not jobs.jobs[next(reversed(jobs.jobs))]['path'].exists()
