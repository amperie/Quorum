"""Attempt-local diagnostic timing, including waits interrupted by the gateway deadline."""
import logging
from contextvars import ContextVar
from threading import Lock
from time import perf_counter


class AttemptTiming:
    def __init__(self) -> None:
        self.lock = Lock()
        self.seconds = {"rate_limit": 0.0, "provider": 0.0}
        self.phase: str | None = None
        self.since = perf_counter()

    def switch(self, phase: str | None) -> None:
        with self.lock:
            now = perf_counter()
            if self.phase:
                self.seconds[self.phase] += now - self.since
            self.phase, self.since = phase, now

    def snapshot(self) -> dict[str, float]:
        with self.lock:
            result = dict(self.seconds)
            if self.phase:
                result[self.phase] += perf_counter() - self.since
            return result


current_attempt: ContextVar[AttemptTiming | None] = ContextVar("model_timing", default=None)


def report_progress(event: dict[str, object]) -> None:
    """Optional operational telemetry must never alter execution or replay evidence."""
    try:
        logging.getLogger("quorum.progress").info("Model diagnostics: %s", "waiting" if event["started"] else
            f"{event['status']} | elapsed {event['seconds']:.2f}s | provider {event['provider_seconds']:.2f}s | pacing {event['pacing_seconds']:.2f}s",
            extra={"model_diagnostics": event})
    except Exception:
        pass
