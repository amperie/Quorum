"""Operational wall-clock measurements, separate from deterministic evidence."""
from collections import defaultdict
from contextlib import contextmanager
from time import perf_counter
from typing import Any

from quorum.services.logging import timed_operation


class TimedStorage:
    def __init__(self, storage: Any) -> None:
        self.storage = storage
        self.seconds: dict[str, float] = defaultdict(float)
        self.calls: dict[str, int] = defaultdict(int)

    @contextmanager
    def recording_session(self, run_id: str):
        start = perf_counter()
        body_seconds = 0.0
        try:
            with self.storage.recording_session(run_id) as writer:
                timed = TimedStorage(writer)
                timed.seconds, timed.calls = self.seconds, self.calls
                body_start = perf_counter()
                try:
                    yield timed
                finally:
                    body_seconds = perf_counter() - body_start
        finally:
            self.seconds["recording_session"] += perf_counter() - start - body_seconds
            self.calls["recording_session"] += 1

    @contextmanager
    def read_session(self):
        start, body_seconds = perf_counter(), 0.0
        try:
            with self.storage.read_session():
                body_start = perf_counter()
                try:
                    yield
                finally:
                    body_seconds = perf_counter() - body_start
        finally:
            self.seconds["read_session"] += perf_counter() - start - body_seconds
            self.calls["read_session"] += 1

    def __getattr__(self, name: str) -> Any:
        value = getattr(self.storage, name)
        if not callable(value) or name.startswith("_"):
            return value

        def measured(*args: Any, **kwargs: Any) -> Any:
            start = perf_counter()
            try:
                with timed_operation(name):
                    return value(*args, **kwargs)
            finally:
                self.seconds[name] += perf_counter() - start
                self.calls[name] += 1
        return measured

    def report(self) -> dict[str, Any]:
        return {"storage_seconds": sum(self.seconds.values()),
                "storage_operations": {name: {"seconds": seconds, "calls": self.calls[name]}
                                       for name, seconds in self.seconds.items()}}
