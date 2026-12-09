"""Budgeted model calls with explicit recording and fail-closed replay."""
import json
import logging
import os
import queue
import random
import re
import threading
import time
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from email.message import Message
from typing import Any, Literal, Protocol
from urllib.error import HTTPError
from urllib.parse import quote

from quorum.core.codec import Codec
from quorum.core.config import ModelBudget
from quorum.core.contracts import Record
from quorum.core.model_errors import (
    ProviderFailure,
    check_response_error,
    classify_error,
    diagnostic,
)


@dataclass(frozen=True, kw_only=True)
class RequestKey(Record):
    run_id: str
    actor_id: str
    decision_index: int
    purpose: str
    attempt: int = 1


@dataclass(frozen=True, kw_only=True)
class ModelRequest(Record):
    key: RequestKey
    provider: str
    model: str
    prompt_version: str
    prompt: str
    output_type: str
    input_token_limit: int
    max_output_tokens: int
    temperature_milli: int = 0


@dataclass(frozen=True, kw_only=True)
class AdapterResponse(Record):
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    model_version: str | None = None


@dataclass(frozen=True, kw_only=True)
class StructuredModelRequest(ModelRequest):
    allow_json_fence: bool = False


@dataclass(frozen=True, kw_only=True)
class JsonObjectModelRequest(StructuredModelRequest):
    allow_trailing_closers: bool = False


@dataclass(frozen=True, kw_only=True)
class ChatMessage(Record):
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True, kw_only=True)
class AgentModelRequest(JsonObjectModelRequest):
    """Framework instructions are separate from scenario prompts and observations."""
    system_prompt: str
    history: tuple[ChatMessage, ...] = ()


def chat_messages(request: ModelRequest) -> list[dict[str, str]]:
    history = request.history if isinstance(request, AgentModelRequest) else ()
    return [{"role": m.role, "content": m.content} for m in history] + [
        {"role": "user", "content": request.prompt}]


@dataclass(frozen=True, kw_only=True)
class ModelResult(Record):
    status: Literal["success", "timeout", "provider_error", "schema_error", "budget_exhausted"]
    output: Record | None = None
    raw_text: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    model_version: str | None = None


@dataclass(frozen=True, kw_only=True)
class ModelCallRecord(Record):
    request: ModelRequest
    request_hash: str
    result: ModelResult
    dispatched: bool
    charged_tokens: int


def final_attempts(records: tuple[ModelCallRecord, ...] | list[ModelCallRecord]) -> list[ModelCallRecord]:
    final: dict[RequestKey, ModelCallRecord] = {}
    for record in records:
        key = replace(record.request.key, attempt=1)
        if key not in final or record.request.key.attempt > final[key].request.key.attempt:
            final[key] = record
    return list(final.values())


class ModelAdapter(Protocol):
    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse: ...


class RoutingAdapter:
    """Actor-bound routes keep hosting settings distinct even for identical model IDs."""

    def __init__(self, routes: Mapping[str, tuple[str, str, ModelAdapter]], *, live: bool) -> None:
        self.routes = dict(routes)
        self.live = live or any(isinstance(a, (HTTPChatAdapter, BedrockAdapter)) or getattr(a, "live", False)
                               for _, _, a in routes.values())

    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse:
        provider, model, adapter = self.routes[request.key.actor_id]
        if (request.provider, request.model) != (provider, model):
            raise ValueError("model request differs from actor route")
        return adapter.complete(request, timeout_seconds)


class FakeAdapter:
    def __init__(self, response: AdapterResponse) -> None:
        self.response = response

    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse:
        return self.response


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int,
                         msg: str, headers: Message, newurl: str) -> None:
        # Do not forward credentials or prompts away from the configured endpoint.
        return None


class HTTPChatAdapter:
    """Explicit opt-in adapter for an OpenAI-compatible chat-completion endpoint."""

    def __init__(self, endpoint: str, api_key_env: str) -> None:
        if not endpoint.startswith("https://") or not api_key_env:
            raise ValueError("live endpoint must be HTTPS and name a credential environment variable")
        self.endpoint, self.api_key_env = endpoint, api_key_env

    def request_body(self, request: ModelRequest) -> dict[str, Any]:
        return {
            "model": request.model, "messages": ([{"role": "system", "content": request.system_prompt}]
                if isinstance(request, AgentModelRequest) else []) + chat_messages(request),
            "temperature": request.temperature_milli / 1000,
            "max_tokens": request.max_output_tokens,
            "response_format": {"type": "json_object"},
        }

    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse:
        key = os.environ.get(self.api_key_env)
        if not key:
            raise ProviderFailure("missing_credentials")
        body = json.dumps(self.request_body(request)).encode()
        http_request = urllib.request.Request(self.endpoint, data=body, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        })
        with urllib.request.build_opener(NoRedirect()).open(http_request, timeout=timeout_seconds) as response:
            data = json.load(response)
        check_response_error(data)
        return self.parse_response(data)

    def parse_response(self, data: dict[str, Any]) -> AdapterResponse:
        usage = data.get("usage") or {}
        return AdapterResponse(text=data["choices"][0]["message"]["content"],
                               input_tokens=usage.get("prompt_tokens"),
                               output_tokens=usage.get("completion_tokens"),
                               model_version=data.get("model"))


class OpenRouterAdapter(HTTPChatAdapter):
    """OpenAI-compatible transport with explicit hosting and price constraints."""

    ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, api_key_env: str, provider: str, input_usd_per_million: float,
                 output_usd_per_million: float, reasoning_effort: str | None = "low",
                 provider_slug: str | None = None) -> None:
        super().__init__(self.ENDPOINT, api_key_env)
        self.provider, self.reasoning_effort = provider, reasoning_effort
        self.provider_slug = provider_slug or provider.lower()
        self.max_price = {"prompt": input_usd_per_million, "completion": output_usd_per_million}

    def request_body(self, request: ModelRequest) -> dict[str, Any]:
        return super().request_body(request) | {
            "provider": {"only": [self.provider_slug], "allow_fallbacks": False,
                         "require_parameters": True, "max_price": self.max_price},
            **({"reasoning": {"effort": self.reasoning_effort}} if self.reasoning_effort else {}),
        }

    def parse_response(self, data: dict[str, Any]) -> AdapterResponse:
        check_response_error(data)
        if str(data.get("provider", "")).lower() != self.provider.lower():
            raise ProviderFailure("unexpected_hosting_provider")
        return super().parse_response(data)


class BedrockAdapter:
    """Bedrock Converse with an explicit bearer token; never use AWS profiles."""

    def __init__(self, region: str | None = None, profile: str | None = None) -> None:
        self.region, self.profile = region, profile

    @staticmethod
    def request_body(request: ModelRequest) -> dict[str, Any]:
        return {"messages": [{"role": m["role"], "content": [{"text": m["content"]}]}
                             for m in chat_messages(request)],
                "system": [{"text": request.system_prompt if isinstance(request, AgentModelRequest) else
                            "Respond only in JSON!! Return the requested JSON object without Markdown."}],
                "inferenceConfig": {"maxTokens": request.max_output_tokens,
                                    "temperature": request.temperature_milli / 1000}}

    def complete(self, request: ModelRequest, timeout_seconds: int) -> AdapterResponse:
        if not 0 <= request.temperature_milli <= 1000:
            raise ValueError("Bedrock temperature must be between 0 and 1000 milli")
        token = os.environ.get("AWS_BEARER_TOKEN_BEDROCK", "").strip()
        if not token:
            raise ProviderFailure("missing_credentials")
        region = self.region or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        if not region or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d+", region):
            raise ValueError("Bedrock requires aws_region, AWS_REGION, or AWS_DEFAULT_REGION")
        domain = "amazonaws.com.cn" if region.startswith("cn-") else "amazonaws.com"
        endpoint = f"https://bedrock-runtime.{region}.{domain}/model/{quote(request.model, safe='')}/converse"
        body = self.request_body(request)
        http_request = urllib.request.Request(endpoint, data=json.dumps(body).encode(), headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        })
        # No redirect can forward the token elsewhere; the gateway owns retries.
        with urllib.request.build_opener(NoRedirect()).open(http_request, timeout=timeout_seconds) as response:
            data = json.load(response)
        usage = data.get("usage") or {}
        return AdapterResponse(
            text="".join(block["text"] for block in data["output"]["message"]["content"]
                         if "text" in block),
            input_tokens=usage.get("inputTokens"), output_tokens=usage.get("outputTokens"),
        )


class ReplayError(RuntimeError):
    pass


class RecordingError(RuntimeError):
    pass


def parse_json(text: str, allow_fence: bool = False, *, allow_trailing_closers: bool = False) -> object:
    if allow_fence:
        fenced = re.fullmatch(r"```(?:json)?[ \t]*\r?\n(.*)\r?\n```", text.strip(), re.DOTALL)
        if fenced:
            text = fenced.group(1)
    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate model-output key")
            result[key] = value
        return result
    try:
        return json.loads(text, object_pairs_hook=unique)
    except json.JSONDecodeError as exc:
        if not allow_trailing_closers or exc.msg != "Extra data":
            raise
        value, end = json.JSONDecoder(object_pairs_hook=unique).raw_decode(text.lstrip())
        # Only redundant closing punctuation after an otherwise complete object.
        # Never accept prose, a second value, missing delimiters or altered fields.
        if not isinstance(value, dict) or not re.fullmatch(r"[}\]]{1,2}", text.lstrip()[end:].strip()):
            raise
        return value


class ModelGateway:
    def __init__(self, budget: ModelBudget, codec: Codec,
                 output_types: Mapping[str, type[Record]],
                 adapter: ModelAdapter | None = None,
                 recorded: tuple[ModelCallRecord, ...] | None = None,
                 record_sink: Callable[[ModelCallRecord], None] | None = None,
                 allow_live: bool = False) -> None:
        if adapter is not None and recorded is not None:
            raise ValueError("replay cannot have a provider adapter")
        if (isinstance(adapter, (HTTPChatAdapter, BedrockAdapter))
                or getattr(adapter, "live", False)) and not allow_live:
            raise ValueError("live calls require explicit opt-in")
        self.budget, self.codec, self.output_types = budget, codec, dict(output_types)
        self.adapter, self.recorded, self.record_sink = adapter, recorded, record_sink
        self.calls = 0
        self.tokens = 0
        self.records: list[ModelCallRecord] = []
        self._seen: set[RequestKey] = set()
        self._failed = False
        self._halted = False
        self._blocked_actors: set[str] = set()
        self.rate_limit_wait_seconds = 0.0
        self.provider_request_seconds = 0.0
        self.provider_wait_seconds = 0.0
        self.retry_wait_seconds = 0.0

    def complete(self, request: ModelRequest) -> ModelResult:
        request = self.json_request(request)
        for retry in range(self.budget.max_retries + 1):
            result = self._complete_attempt(request)
            info = self.retry_info(result)
            reserved = request.input_token_limit + request.max_output_tokens
            delay = max(float(info.get("retry_after_seconds", 0)),
                        min(self.budget.retry_max_seconds, self.budget.retry_base_seconds * 2**retry))
            again = (info.get("retryable") is True and retry < self.budget.max_retries
                     and delay <= self.budget.retry_max_seconds and self.calls < self.budget.max_calls
                     and self.tokens + reserved <= self.budget.max_tokens)
            if not again:
                if info.get("code") == "deadline_exceeded_inflight":
                    self._blocked_actors.add(request.key.actor_id)
                if self.budget.stop_on_error and result.status != "success":
                    self._halted = True
                return result
            if self.recorded is None:
                wait_started = time.perf_counter()
                time.sleep(min(self.budget.retry_max_seconds, delay + random.uniform(0, delay * 0.25)))
                self.retry_wait_seconds += time.perf_counter() - wait_started
            request = self.retry_request(request, result)
        raise AssertionError("unreachable retry state")

    def retry_info(self, result: ModelResult) -> dict[str, Any]:
        if result.status == "schema_error":
            return {"retryable": self.budget.retry_schema_errors}
        return diagnostic(result.raw_text) if result.status in {"provider_error", "timeout"} else {}

    @staticmethod
    def json_request(request: ModelRequest) -> ModelRequest:
        prefix = "Respond only in JSON!!\n"
        return request if request.prompt.startswith(prefix) else replace(request, prompt=prefix + request.prompt)

    @staticmethod
    def retry_request(request: ModelRequest, result: ModelResult) -> ModelRequest:
        correction = ("\nPrevious response failed schema validation. Return one complete JSON object "
                      "with the requested fields/types. Numbers must be JSON numbers, never strings "
                      "or empty strings. Use empty strings, not null, for unused string fields. "
                      "Keep requested explanations inside their JSON string fields. No text outside the JSON object. "
                      "The response must end with the object's closing brace, without a trailing bracket or comma.")
        prompt = request.prompt
        if result.status == "schema_error" and not prompt.endswith(correction):
            prompt += correction
        return replace(request, prompt=prompt, key=replace(request.key, attempt=request.key.attempt + 1))

    def complete_batch(self, requests: tuple[ModelRequest, ...]) -> tuple[ModelResult, ...]:
        """Coordinator-only entry point; reserve and record in supplied deterministic order."""
        requests = tuple(self.json_request(request) for request in requests)
        if self.budget.max_concurrency == 1:
            return tuple(self.complete(request) for request in requests)
        from quorum.core.model_concurrency import complete_batch
        return complete_batch(self, requests)

    def _validate_request(self, request: ModelRequest) -> str:
        if self._failed:
            raise RecordingError("gateway stopped after recording failure")
        if request.key in self._seen:
            raise ValueError("duplicate logical model request")
        if (request.input_token_limit < 0 or request.max_output_tokens <= 0
                or request.key.decision_index < 0 or request.key.attempt < 1
                or not 0 <= request.temperature_milli <= 2000
                or not all((request.provider, request.model, request.prompt_version,
                            request.key.run_id, request.key.actor_id, request.key.purpose))):
            raise ValueError("invalid model request")
        if request.output_type not in self.output_types:
            raise ValueError("unregistered model output schema")
        return self.codec.digest(request)

    def _complete_attempt(self, request: ModelRequest) -> ModelResult:
        request_hash = self._validate_request(request)
        if self.recorded is not None:
            index = len(self.records)
            if index >= len(self.recorded):
                raise ReplayError("recorded model response is missing")
            record = self.recorded[index]
            if record.request != request or record.request_hash != request_hash:
                raise ReplayError("recorded model request differs")
            reserved = request.input_token_limit + request.max_output_tokens
            allowed = (not self._halted and request.key.actor_id not in self._blocked_actors
                       and self.calls < self.budget.max_calls
                       and self.tokens + reserved <= self.budget.max_tokens)
            if record.dispatched != allowed:
                raise ReplayError("recorded dispatch disagrees with budget")
            result = record.result
            reported = (result.input_tokens, result.output_tokens)
            expected_charge = reserved
            if all(n is None or n >= 0 for n in reported):
                expected_charge = ((result.input_tokens if result.input_tokens is not None
                                    else request.input_token_limit)
                                   + (result.output_tokens if result.output_tokens is not None
                                      else request.max_output_tokens))
            if record.charged_tokens != (expected_charge if record.dispatched else 0):
                raise ReplayError("invalid recorded token charge")
            if not record.dispatched and result.status != "budget_exhausted":
                raise ReplayError("undispatched call cannot have a provider result")
            if result.status == "success" and type(result.output) is not self.output_types[request.output_type]:
                raise ReplayError("recorded result does not match output schema")
        else:
            record = self._call(request, request_hash)
        # Account for dispatched calls even when recording fails; never permit a free retry.
        self._seen.add(request.key)
        self.calls += int(record.dispatched)
        self.tokens += record.charged_tokens
        if self.record_sink is not None:
            try:
                self.record_sink(record)
            except Exception as exc:
                self._failed = True
                raise RecordingError("model response recording failed") from exc
        self.records.append(record)
        return record.result

    def assert_replay_consumed(self) -> None:
        if self.recorded is not None and len(self.records) != len(self.recorded):
            raise ReplayError("unused recorded model responses")

    def _call(self, request: ModelRequest, request_hash: str) -> ModelCallRecord:
        from quorum.core.model_errors import is_throttle
        from quorum.core.model_timing import report_progress
        started = time.perf_counter()
        provider, pacing = self.provider_request_seconds, self.rate_limit_wait_seconds
        report_progress({"key": request_hash, "started": True})
        record = None
        try:
            record = self._dispatch_call(request, request_hash)
            return record
        finally:
            report_progress({"key": request_hash, "started": False,
                "status": record.result.status if record else "gateway_error",
                "rate_limited": bool(record and record.result.status == "provider_error"
                                     and is_throttle(diagnostic(record.result.raw_text))),
                "attempt": request.key.attempt, "dispatched": record.dispatched if record else False,
                "seconds": time.perf_counter() - started,
                "provider_seconds": self.provider_request_seconds - provider,
                "pacing_seconds": self.rate_limit_wait_seconds - pacing,
                "input_tokens": record.result.input_tokens if record else None,
                "output_tokens": record.result.output_tokens if record else None})

    def _dispatch_call(self, request: ModelRequest, request_hash: str) -> ModelCallRecord:
        reserved = request.input_token_limit + request.max_output_tokens
        if (self._halted or request.key.actor_id in self._blocked_actors or self.calls >= self.budget.max_calls
                or self.tokens + reserved > self.budget.max_tokens):
            return ModelCallRecord(request=request, request_hash=request_hash,
                result=ModelResult(status="budget_exhausted", raw_text=json.dumps({"model_error": {
                    "code": "prior_failure" if self._halted else "actor_inflight" if request.key.actor_id in self._blocked_actors
                    else "call_budget" if self.calls >= self.budget.max_calls
                    else "token_budget", "retryable": False}})), dispatched=False, charged_tokens=0)
        if self.adapter is None:
            raise ValueError("a model adapter must be configured")
        responses: queue.Queue[AdapterResponse | Exception] = queue.Queue(maxsize=1)
        adapter = self.adapter
        from quorum.core.model_timing import AttemptTiming, current_attempt
        attempt_timing = AttemptTiming()
        def invoke() -> None:
            token = current_attempt.set(attempt_timing)
            attempt_timing.switch("provider")
            try:
                responses.put(adapter.complete(request, self.budget.timeout_seconds))
            except Exception as exc:
                if isinstance(exc, HTTPError):
                    # Error bodies can block too; keep their reads inside the deadline.
                    exc = ProviderFailure(**classify_error(exc))
                responses.put(exc)
            finally:
                attempt_timing.switch(None)
                current_attempt.reset(token)
        threading.Thread(target=invoke, daemon=True).start()
        charged = reserved
        response: AdapterResponse | Exception | None = None
        started = time.monotonic()
        try:
            wait_started = time.perf_counter()
            try:
                response = responses.get(timeout=self.budget.timeout_seconds + self.budget.deadline_grace_seconds)
            finally:
                self.provider_wait_seconds += time.perf_counter() - wait_started
                measured = attempt_timing.snapshot()
                self.rate_limit_wait_seconds += measured["rate_limit"]
                self.provider_request_seconds += measured["provider"]
            if isinstance(response, Exception):
                details = classify_error(response)
                details["duration_ms"] = round((time.monotonic() - started) * 1000)
                logging.getLogger(__name__).warning("Model call %s attempt %s failed: %s (HTTP %s, retryable=%s)",
                    request_hash[:12], request.key.attempt, details["code"], details.get("http_status"), details["retryable"])
                return ModelCallRecord(request=request, request_hash=request_hash,
                    result=ModelResult(status="timeout" if isinstance(response, TimeoutError) else "provider_error",
                                       raw_text=json.dumps({"model_error": details}, sort_keys=True)), dispatched=True,
                    charged_tokens=charged)
            if not isinstance(response, AdapterResponse):
                raise TypeError("adapter returned wrong response type")
            usage = (response.input_tokens, response.output_tokens)
            if any(n is not None and n < 0 for n in usage):
                raise ValueError("negative provider usage")
            charged = ((response.input_tokens if response.input_tokens is not None
                        else request.input_token_limit)
                       + (response.output_tokens if response.output_tokens is not None
                          else request.max_output_tokens))
            if self.budget.require_usage and any(type(n) is not int or n < 0 for n in usage):
                raise ValueError("complete nonnegative integer usage is required")
            data = parse_json(response.text, isinstance(request, StructuredModelRequest) and request.allow_json_fence,
                              allow_trailing_closers=isinstance(request, JsonObjectModelRequest) and request.allow_trailing_closers)
            if not isinstance(data, dict):
                raise ValueError("model output must be a JSON object")
            output = self.output_types[request.output_type](**data)
            self.codec.dumps(output)
            overrun = ((response.input_tokens is not None
                        and response.input_tokens > request.input_token_limit)
                       or (response.output_tokens is not None
                           and response.output_tokens > request.max_output_tokens)
                       or self.tokens + charged > self.budget.max_tokens)
            result = (ModelResult(status="budget_exhausted") if overrun else
                      ModelResult(status="success", output=output))
        except queue.Empty:
            # The worker may still be sending a billable request. Never overlap it.
            result = ModelResult(status="timeout", raw_text=json.dumps({"model_error": {
                "code": "deadline_exceeded_inflight", "retryable": False,
                "duration_ms": (self.budget.timeout_seconds + self.budget.deadline_grace_seconds) * 1000}}))
        except (ValueError, TypeError, KeyError):
            result = ModelResult(status="schema_error")
        except Exception:
            result = ModelResult(status="provider_error")
        if isinstance(response, AdapterResponse):
            result = replace(result, raw_text=response.text, input_tokens=response.input_tokens,
                             output_tokens=response.output_tokens,
                             model_version=response.model_version)
        return ModelCallRecord(request=request, request_hash=request_hash, result=result,
                               dispatched=True, charged_tokens=charged)
