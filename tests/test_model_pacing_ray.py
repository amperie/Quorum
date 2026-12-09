import sys
import time

import pytest

from quorum.services.model_pacing import shared_pacer


def paced_worker(actor):
    from quorum.core.model_routing import PacedAdapter, pacing_scope
    from quorum.core.models import AdapterResponse
    from quorum.services.model_pacing import RayPacer
    from tests.test_model_failure_regressions import request
    times = []
    class Adapter:
        def complete(self, request, timeout):
            times.append(time.monotonic())
            return AdapterResponse(text="{}")
    with pacing_scope(RayPacer(actor)):
        adapter = PacedAdapter(Adapter(), "shared-fake-quota", 1200)
        for _ in range(5):
            adapter.complete(request(), 20)
    return times


def test_real_ray_workers_share_admission_without_provider_calls():
    ray = pytest.importorskip("ray")
    ray.init(address="local", num_cpus=2, include_dashboard=False)
    try:
        options = {"runtime_env": {"py_executable": sys.executable}}
        actor = shared_pacer(ray, options)
        assert shared_pacer(ray, options) == actor
        worker = ray.remote(num_cpus=1, **options)(paced_worker)
        a, b = ray.get([worker.remote(actor), worker.remote(actor)], timeout=90)
        times = sorted(a + b)
        assert len(times) == 10
        assert times[-1] - times[0] >= .43  # Nine shared 50ms slots, not two independent schedules.
        ray.kill(actor)
    finally:
        ray.shutdown()
