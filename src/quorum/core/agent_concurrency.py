"""Cooperative model-call barriers for synchronous, independent agent policies."""
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from quorum.core.models import ModelGateway, ModelRequest, ModelResult, RecordingError, ReplayError


class ModelChannel:
    """Workers submit requests; only the decision coordinator accesses the gateway."""

    def __init__(self) -> None:
        self.messages: queue.Queue[tuple[ModelRequest | None, Future[ModelResult] | None]] = queue.Queue()
        self.lock = threading.Lock()
        self.pending: Future[ModelResult] | None = None
        self.closed = False

    def complete(self, request: ModelRequest) -> ModelResult:
        with self.lock:
            if self.closed:
                raise RecordingError("decision batch stopped")
            if self.pending is not None and not self.pending.done():
                raise ValueError("an agent must await its previous model request")
            response: Future[ModelResult] = Future()
            self.pending = response
            self.messages.put((request, response))
        return response.result()

    def close(self) -> None:
        with self.lock:
            self.closed = True
            if self.pending is not None and not self.pending.done():
                self.pending.set_exception(RecordingError("decision batch stopped"))


def run_policies(jobs: list[Callable[[ModelChannel], Any]], gateway: ModelGateway) -> list[Any]:
    """Bound actor workers; join each model-call wave in stable input order."""
    outcomes: list[Any] = []
    width = gateway.budget.max_concurrency
    for start in range(0, len(jobs), width):
        selected = jobs[start:start + width]
        channels = [ModelChannel() for _ in selected]

        def invoke(job: Callable[[ModelChannel], Any], channel: ModelChannel) -> Any:
            try:
                return job(channel)
            except Exception as exc:
                return exc
            finally:
                channel.messages.put((None, None))

        with ThreadPoolExecutor(max_workers=width, thread_name_prefix="quorum-agent") as pool:
            workers = [pool.submit(invoke, job, channel) for job, channel in zip(selected, channels, strict=True)]
            active = list(range(len(selected)))
            try:
                while active:
                    requests = []
                    responses = []
                    for index in tuple(active):
                        request, response = channels[index].messages.get()
                        if request is None:
                            outcome = workers[index].result()
                            if isinstance(outcome, (ReplayError, RecordingError)):
                                raise outcome
                            active.remove(index)
                            continue
                        assert response is not None
                        try:
                            gateway._validate_request(request)
                        except (ValueError, TypeError) as exc:
                            response.set_exception(exc)
                            continue
                        requests.append(request)
                        responses.append(response)
                    if requests:
                        values = gateway.complete_batch(tuple(requests))
                        for response, value in zip(responses, values, strict=True):
                            response.set_result(value)
                outcomes.extend(worker.result() for worker in workers)
            finally:
                for channel in channels:
                    channel.close()
    return outcomes
