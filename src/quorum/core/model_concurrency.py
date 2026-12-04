"""Deterministic, budget-reserved model waves. Only the coordinator mutates the gateway."""
import random
import time
from concurrent.futures import ThreadPoolExecutor

from quorum.core.models import (
    ModelCallRecord,
    ModelGateway,
    ModelRequest,
    ModelResult,
    RecordingError,
    ReplayError,
)


def complete_batch(gateway: ModelGateway, requests: tuple[ModelRequest, ...]) -> tuple[ModelResult, ...]:
    if len({r.key for r in requests}) != len(requests):
        raise ValueError("duplicate logical model request in batch")
    for request in requests:
        gateway._validate_request(request)
    results: dict[int, ModelResult] = {}
    pending = [(i, request, 0, 0.0) for i, request in enumerate(requests)]
    while pending:
        following = []
        width = gateway.budget.max_concurrency
        for offset in range(0, len(pending), width):
            wave = pending[offset:offset + width]
            reserved_calls = reserved_tokens = 0
            children: list[ModelGateway] = []
            delays = []
            for _, request, _, wait in wave:
                gateway._validate_request(request)
                reservation = request.input_token_limit + request.max_output_tokens
                allowed = (not gateway._halted and request.key.actor_id not in gateway._blocked_actors
                           and gateway.calls + reserved_calls < gateway.budget.max_calls
                           and gateway.tokens + reserved_tokens + reservation <= gateway.budget.max_tokens)
                recorded = None
                if gateway.recorded is not None:
                    index = len(gateway.records) + len(children)
                    if index >= len(gateway.recorded):
                        raise ReplayError("recorded model response is missing")
                    recorded = (gateway.recorded[index],)
                budget = gateway.budget.model_copy(update={"max_calls": int(allowed), "max_tokens": reservation,
                    "max_concurrency": 1, "max_retries": 0})
                child = ModelGateway(budget, gateway.codec, gateway.output_types, adapter=gateway.adapter,
                                     recorded=recorded, allow_live=True)
                # Preserve the reason an attempt was not admitted, including global stop semantics.
                child._halted = gateway._halted
                child._blocked_actors = gateway._blocked_actors.copy()
                if not allowed and not child._halted and gateway.calls + reserved_calls < gateway.budget.max_calls:
                    child.budget = budget.model_copy(update={"max_calls": 1, "max_tokens": 0})
                children.append(child)
                if allowed:
                    reserved_calls += 1
                    reserved_tokens += reservation
                    delays.append(wait)
            delay = max(delays, default=0.0)
            if delay and gateway.recorded is None:
                started = time.perf_counter()
                time.sleep(min(gateway.budget.retry_max_seconds, delay + random.uniform(0, delay * .25)))
                gateway.retry_wait_seconds += time.perf_counter() - started
            started = time.perf_counter()
            if gateway.recorded is None and reserved_calls:
                with ThreadPoolExecutor(max_workers=width, thread_name_prefix="quorum-model") as pool:
                    futures = [pool.submit(child.complete, item[1]) for child, item in zip(children, wave, strict=True)]
                    for future in futures:
                        future.result()
                gateway.provider_wait_seconds += time.perf_counter() - started
            else:
                for child, item in zip(children, wave, strict=True):
                    child.complete(item[1])
            gateway.rate_limit_wait_seconds += sum(c.rate_limit_wait_seconds for c in children)
            gateway.provider_request_seconds += sum(c.provider_request_seconds for c in children)
            records: list[ModelCallRecord] = [child.records[0] for child in children]
            # All dispatched work is charged even if a later durable recording fails.
            gateway.calls += sum(int(r.dispatched) for r in records)
            gateway.tokens += sum(r.charged_tokens for r in records)
            gateway._seen.update(r.request.key for r in records)
            for record in records:
                try:
                    if gateway.record_sink is not None:
                        gateway.record_sink(record)
                except Exception as exc:
                    gateway._failed = True
                    raise RecordingError("model response recording failed") from exc
                gateway.records.append(record)
            retryable = []
            for (index, request, retry, _), record in zip(wave, records, strict=True):
                result = record.result
                results[index] = result
                info = gateway.retry_info(result)
                wait = max(float(info.get("retry_after_seconds", 0)),
                           min(gateway.budget.retry_max_seconds, gateway.budget.retry_base_seconds * 2**retry))
                again = (info.get("retryable") is True and retry < gateway.budget.max_retries
                         and wait <= gateway.budget.retry_max_seconds and gateway.calls < gateway.budget.max_calls
                         and gateway.tokens + request.input_token_limit + request.max_output_tokens <= gateway.budget.max_tokens)
                if info.get("code") == "deadline_exceeded_inflight":
                    gateway._blocked_actors.add(request.key.actor_id)
                if gateway.budget.stop_on_error and not again and result.status != "success":
                    gateway._halted = True
                if again:
                    retryable.append((index, gateway.retry_request(request, result), retry + 1, wait))
            if not gateway._halted:
                following.extend(retryable)
        pending = [] if gateway._halted else following
    return tuple(results[i] for i in range(len(requests)))
