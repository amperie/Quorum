# Model error diagnostics and retries

## Runtime failures versus provider results

Framework agents record `core.agent_turn` independently of model results. Turn
statuses are `finished`, `incomplete`, `budget_exhausted`, `timeout`, `cancelled`,
and `error`. A successful intermediate model call does not establish a successful
turn. Only explicit completion releases actions; a failed turn discards staged
simulation proposals. Tool calls separately record success, proposed, denied,
timeout, or validation/execution error.

Per-turn `runtime_limits` constrain reasoning/tool steps; gateway call/token limits
and retries still apply to provider attempts. An oversized framework context can
fail before a provider call, so inspect turn events even when there is no model
record. Async deadlines are cooperative; trusted blocking code cannot be forcibly
cancelled. See [runtime limits and replay boundaries](agent-runtime.md).

Provider errors are classified without saving exception messages, provider error
bodies, URLs, prompts or credentials in diagnostics. Safe fields include an
allowlisted classification, HTTP status, UUID-shaped request ID when available,
retryability, retry delay and elapsed milliseconds. Unknown exceptions retain
only their class name and an explicit unknown classification.

The existing record schema is preserved. Failed transport/adapter results use a
`model_error` JSON envelope in `ModelResult.raw_text` (there was no usable model
response). Successful outputs and malformed model-output responses keep their
original raw text. Backend model-call rows expose diagnostics as `error_json` and
failure timing as `duration_ms`. Console warnings include a request-hash prefix,
attempt number and safe classification. Older failures whose cause was discarded
cannot be reconstructed from these new diagnostics.

## Retry behavior

- Retry HTTP 408/429/500/502/503/504, recognized provider overload/unavailability,
  completed transport timeouts, connection failures and temporary DNS failures.
  Recognized Bedrock throttling/unavailability/timeouts are also retryable.
- Stop on authentication, credits, access, invalid parameters, unavailable model
  identifiers, TLS/configuration errors, unexpected hosting providers and invalid
  output schemas. Unknown failures are not blindly retried.
- Detect top-level and choice-level errors inside HTTP 200 responses. Allowlisted
  typed error classifications take precedence over a misleading generic status.
- Use bounded exponential backoff plus jitter; respect `Retry-After`. If the
  requested wait exceeds the configured maximum, stop rather than retry early.
- Do not retry a gateway deadline while its worker might still be in flight.
  Reading and sanitizing HTTP error bodies also runs inside that deadline.
  This blocks further dispatch for that actor even with `stop_on_error: false`;
  enabling `stop_on_error` also stops later gateway dispatch. Python cannot
  forcibly cancel the worker. Replay applies the recorded guards. A worker that returns a transport timeout is eligible for a bounded retry.
- Preserve the HTTP status classification when an error body has no recognized
  classification; a generic JSON error or malformed response shape must not turn
  a retryable HTTP 503 into a permanent failure.
- Persist and charge each attempt before the next dispatch. Recording failures
  stop immediately. No implicit SDK retries, provider fallback or study reruns.

`RequestKey.attempt` distinguishes physical requests. Retries count against call
and token caps, and unknown usage keeps its full token reservation. After the last
unsuccessful attempt, `stop_on_error` blocks later decisions. Diagnostics distinguish
that failure guard from call or token exhaustion; neither implies depleted credits.

Replay consumes the recorded attempt sequence without provider calls or sleeping,
validates request identities and token charges, and returns the recorded final
logical result. E1 reports retain physical attempts, intermediate failures, unknown
usage and retry counts separately from final decision success. Conservative dollar
bounds reserve full-context headroom for possible uncertain attempts.

## Verification

Focused gateway, HTTP/Bedrock/OpenRouter, E1 and backend recording/replay tests
passed 108 cases before the final full-window retry check. Coverage includes
redaction, permanent versus transient errors, retry caps, `Retry-After`, recording
failure, a still-running deadline, HTTP 200 error envelopes, persisted diagnostics
and offline replay. No new paid provider call is required for these injected tests.

Provider reference: [OpenRouter errors and debugging](https://openrouter.ai/docs/api_reference/errors-and-debugging).

The final full-window injected-retry test also passed in 306.38 seconds: 50 logical
E1 decisions, 51 physical attempts, retained unknown retry usage, a passing
conservative cost check and exact offline replay. Combined verification is 109
passing tests, plus affected Ruff/mypy, documentation targets and whitespace checks.
No new paid live pilot was started during this implementation task.
