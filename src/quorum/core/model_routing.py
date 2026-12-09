"""Paced dispatch, with an injectable shared coordinator for distributed runs."""
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from math import ceil
from typing import Protocol
from urllib.error import HTTPError

from quorum.core.model_errors import ProviderFailure, classify_error, is_throttle
from quorum.core.models import (
    AdapterResponse,
    BedrockAdapter,
    HTTPChatAdapter,
    ModelAdapter,
    ModelRequest,
)


class Pacer(Protocol):
    def acquire(self, key: str, rpm: int) -> float: ...
    def throttle(self, key: str, rpm: int, retry_after: float) -> None: ...


class DispatchPacer:
    """Admission is atomic; sleeping callers never reserve future dispatch slots."""
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.next: dict[str, float] = {}
        self.penalties: dict[str, tuple[float, float]] = {}
        self.rates: dict[str, int] = {}

    def acquire(self, key: str, rpm: int) -> float:
        with self.lock:
            now = time.monotonic()
            self.rates[key] = min(rpm, self.rates.get(key, rpm))
            wait = max(0.0, self.next.get(key, now) - now)
            if not wait:
                multiplier, until = self.penalties.get(key, (1.0, 0.0))
                self.next[key] = now + 60 / self.rates[key] * (multiplier if now < until else 1)
            return wait

    def throttle(self, key: str, rpm: int, retry_after: float) -> None:
        with self.lock:
            now = time.monotonic()
            factor, until = self.penalties.get(key, (1.0, 0.0))
            factor = min(16.0, (factor if now < until else 1) * 2)
            self.penalties[key] = (factor, now + 300)
            cooldown = max(retry_after, 60 / min(rpm, self.rates.get(key, rpm)) * factor)
            self.next[key] = max(self.next.get(key, now), now + cooldown)


_local_pacer = DispatchPacer()
_shared_pacer: Pacer | None = None


@contextmanager
def pacing_scope(pacer: Pacer | None) -> Iterator[None]:
    global _shared_pacer
    previous, _shared_pacer = _shared_pacer, pacer
    try:
        yield
    finally:
        _shared_pacer = previous


class PacedAdapter:
    def __init__(self, adapter: ModelAdapter, key: str, requests_per_minute: int) -> None:
        self.adapter, self.key, self.rpm = adapter, key, requests_per_minute
        self.pacer = _shared_pacer or _local_pacer
        self.live = isinstance(adapter, (HTTPChatAdapter, BedrockAdapter)) or getattr(adapter, "live", False)

    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse:
        from quorum.core.model_timing import current_attempt
        timing = current_attempt.get()
        deadline = time.monotonic() + timeout_seconds
        if timing:
            timing.switch("rate_limit")
        try:
            while True:
                wait = self.pacer.acquire(self.key, self.rpm)
                if not wait:
                    break
                if wait >= deadline - time.monotonic() - 1:
                    raise ProviderFailure("local_rate_limit", retryable=True, retry_after_seconds=wait)
                time.sleep(wait)
        finally:
            if timing:
                timing.switch("provider")
        remaining = ceil(deadline - time.monotonic())
        if remaining < 1:
            raise ProviderFailure("local_rate_limit", retryable=True)
        try:
            return self.adapter.complete(request, remaining)
        except Exception as exc:
            details = classify_error(exc)
            if is_throttle(details):
                self.pacer.throttle(self.key, self.rpm, float(details.get("retry_after_seconds", 0)))
            if isinstance(exc, HTTPError):
                raise ProviderFailure(**details) from None  # classify_error consumed its body.
            raise
