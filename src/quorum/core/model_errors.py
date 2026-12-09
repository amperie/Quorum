"""Allowlisted provider diagnostics: never retain exception messages or bodies."""
import json
import re
import socket
import ssl
import time
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError

TRANSIENT = {408, 429, 500, 502, 503, 504}
AWS_TRANSIENT = {"ThrottlingException", "ServiceUnavailableException", "InternalServerException",
                 "ModelNotReadyException", "ModelTimeoutException"}
AWS_PERMANENT = {"AccessDeniedException", "ValidationException", "ResourceNotFoundException",
                 "UnrecognizedClientException", "ExpiredTokenException"}
TYPED_TRANSIENT = {"rate_limit_exceeded", "provider_overloaded", "provider_unavailable", "timeout", "server"}
TYPED_PERMANENT = {"authentication", "permission_denied", "payment_required", "not_found",
                   "context_length_exceeded", "invalid_request", "invalid_prompt", "refusal",
                   "content_policy_violation"}


class ProviderFailure(Exception):
    def __init__(self, code: str, retryable: bool = False, **details: Any) -> None:
        super().__init__(code)
        self.details = {"code": code, "retryable": retryable, **details}


def is_throttle(details: dict[str, Any]) -> bool:
    return details.get("http_status") == 429 or details.get("code") in {"rate_limit", "rate_limit_exceeded", "ThrottlingException"}


def retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0.0, seconds) if 0 <= seconds < float("inf") else None


def http_failure(status: int, headers: Any = None) -> ProviderFailure:
    code = {401: "authentication", 402: "insufficient_credits", 403: "access_denied",
            404: "not_found", 408: "request_timeout", 429: "rate_limit"}.get(
                status, "server_error" if status >= 500 else "request_rejected")
    details: dict[str, Any] = {"http_status": status}
    if headers:
        delay = retry_after(headers.get("Retry-After"))
        if delay is not None:
            details["retry_after_seconds"] = delay
        request_id = headers.get("x-request-id") or headers.get("x-amzn-requestid")
        if isinstance(request_id, str) and re.fullmatch(r"[a-fA-F0-9-]{32,36}", request_id):
            details["request_id"] = request_id
    return ProviderFailure(code, status in TRANSIENT, **details)


def check_response_error(data: Any) -> None:
    if not isinstance(data, dict):
        raise ProviderFailure("invalid_response")
    choices = data.get("choices")
    error = data.get("error")
    if not error and isinstance(choices, list) and choices and isinstance(choices[0], dict):
        error = choices[0].get("error")
    if error:
        code = error.get("code") if isinstance(error, dict) else None
        metadata = error.get("metadata") if isinstance(error, dict) else None
        typed = metadata.get("error_type") if isinstance(metadata, dict) else None
        if isinstance(typed, str) and typed in TYPED_TRANSIENT | TYPED_PERMANENT:
            details = {"http_status": code} if type(code) is int and 400 <= code <= 599 else {}
            raise ProviderFailure(typed, typed in TYPED_TRANSIENT, **details)
        if type(code) is int and 400 <= code <= 599:
            raise http_failure(code)
        raise ProviderFailure("provider_response_error")


def classify_error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, ProviderFailure):
        return exc.details.copy()
    if isinstance(exc, HTTPError):
        result = http_failure(exc.code, exc.headers).details.copy()
        try:
            check_response_error(json.loads(exc.read(65536)))
        except ProviderFailure as failure:
            if failure.details["code"] not in {"invalid_response", "provider_response_error"}:
                result.update(failure.details)
            result["http_status"] = exc.code
        except (ValueError, OSError, TypeError):
            pass
        finally:
            exc.close()
        return result
    if isinstance(exc, ssl.SSLError):
        return {"code": "tls_error", "retryable": False}
    if isinstance(exc, URLError):
        return classify_error(exc.reason) if isinstance(exc.reason, Exception) else {
            "code": "connection_error", "retryable": True}
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return {"code": "transport_timeout" if isinstance(exc, TimeoutError) else "connection_error",
                "retryable": True}
    if isinstance(exc, socket.gaierror):
        return {"code": "dns_error", "retryable": exc.errno == socket.EAI_AGAIN}
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error")
        aws_code = error.get("Code") if isinstance(error, dict) else None
        if isinstance(aws_code, str) and aws_code in AWS_TRANSIENT | AWS_PERMANENT:
            metadata = response.get("ResponseMetadata") or {}
            status = metadata.get("HTTPStatusCode") if isinstance(metadata, dict) else None
            details = http_failure(status, {"x-amzn-requestid": metadata.get("RequestId")}).details if type(status) is int else {}
            return {**details, "code": aws_code, "retryable": aws_code in AWS_TRANSIENT}
    name = type(exc).__name__
    if name in {"EndpointConnectionError", "ConnectionClosedError", "ConnectTimeoutError", "ReadTimeoutError"}:
        return {"code": name, "retryable": True}
    if name in {"NoCredentialsError", "PartialCredentialsError", "ProfileNotFound"}:
        return {"code": name, "retryable": False}
    return {"code": "invalid_response" if isinstance(exc, (KeyError, TypeError, ValueError))
            else "unexpected_adapter_error", "retryable": False,
            "exception_type": name if re.fullmatch(r"[A-Za-z_]{1,64}", name) else "Exception"}


def diagnostic(text: str | None) -> dict[str, Any]:
    try:
        value = json.loads(text or "null")
        return value["model_error"] if isinstance(value, dict) and isinstance(value.get("model_error"), dict) else {}
    except (ValueError, TypeError):
        return {}
