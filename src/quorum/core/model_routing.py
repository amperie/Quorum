"""Process-wide paced dispatch shared by profiles and serial simulation runs."""
import threading
import time

from quorum.core.model_errors import ProviderFailure
from quorum.core.models import (
    AdapterResponse,
    BedrockAdapter,
    HTTPChatAdapter,
    ModelAdapter,
    ModelRequest,
)

_lock = threading.Lock()
_next: dict[str, float] = {}


class PacedAdapter:
    def __init__(self, adapter: ModelAdapter, key: str, requests_per_minute: int) -> None:
        self.adapter, self.key, self.rpm = adapter, key, requests_per_minute
        self.live = isinstance(adapter, (HTTPChatAdapter, BedrockAdapter)) or getattr(adapter, "live", False)

    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse:
        with _lock:
            now = time.monotonic()
            due = max(now, _next.get(self.key, now))
            wait = due - now
            if wait >= timeout_seconds - 1:
                raise ProviderFailure("local_rate_limit", retryable=True)
            _next[self.key] = due + 60 / self.rpm
        if wait:
            from quorum.core.model_timing import current_attempt
            timing = current_attempt.get()
            if timing:
                timing.switch("rate_limit")
            try:
                time.sleep(wait)
            finally:
                if timing:
                    timing.switch("provider")
        return self.adapter.complete(request, max(1, int(timeout_seconds - wait)))
