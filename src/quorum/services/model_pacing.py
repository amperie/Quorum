"""Ray-wide quota admission; limiter loss fails closed instead of bypassing pacing."""
from quorum.core.model_errors import ProviderFailure
from quorum.core.model_routing import DispatchPacer


def has_paced_models(value):
    if isinstance(value, dict):
        return bool(value.get("live") and value.get("requests_per_minute")) or any(has_paced_models(v) for v in value.values())
    return isinstance(value, list) and any(has_paced_models(v) for v in value)


def shared_pacer(ray, worker_options):
    return ray.remote(num_cpus=0, **worker_options)(DispatchPacer).options(
        name="quorum-model-pacing-v1", namespace="quorum-model-pacing",
        lifetime="detached", get_if_exists=True).remote()


class RayPacer:
    def __init__(self, actor):
        self.actor = actor

    def invoke(self, method, *args):
        import ray
        try:
            return ray.get(getattr(self.actor, method).remote(*args), timeout=10)
        except Exception:
            raise ProviderFailure("pacing_unavailable", retryable=False) from None

    def acquire(self, key, rpm):
        return self.invoke("acquire", key, rpm)

    def throttle(self, key, rpm, retry_after):
        self.invoke("throttle", key, rpm, retry_after)
