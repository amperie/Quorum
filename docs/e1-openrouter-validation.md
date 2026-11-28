# E1 OpenRouter validation

Use `configs/e1/e1_openrouter.yaml` for the OpenRouter recipe. Bedrock Nova access
was subsequently verified; see [Bedrock status](e1-bedrock-validation.md). This recipe selects
`openai/gpt-oss-20b` hosted by Groq, with fallback disabled, low reasoning effort,
JSON responses and 2,048 output tokens including reasoning. The adapter inherits
the existing HTTP transport and implements the same `ModelAdapter` protocol.
Bedrock Nova Micro and Haiku recipes remain available for comparison.

Save `OPENROUTER_API_KEY` in the repository's ignored `.env` file. Fund the
OpenRouter account separately; AWS credits do not fund OpenRouter requests.
Never put keys in recipes or artifacts.

From `E:/Programming/agent_swarm`, inspect the offline plan:

```powershell
uv run --directory Quorum --locked --all-extras python -m quorum.experiments.e1.live plan --config configs/e1/e1_openrouter.yaml --stage pilot
```

Run the two-call smoke check and five seed-0 arms:

```powershell
uv run --directory Quorum --env-file E:/Programming/agent_swarm/Quorum/.env --locked --all-extras python -m quorum.experiments.e1.live run --config configs/e1/e1_openrouter.yaml --storage-config config.yaml --stage pilot
```

Use `--stage smoke` for just the contract/usage/replay checks. The pilot reserves
254 logical calls, up to 762 attempts and 7,802,880 reserved tokens. The largest individual run's conservative bound
is $9.0402816 against the authorized $10/run ceiling, including context headroom
for every possible uncertain retry and terminal failure. These bounds exclude credit purchase fees/taxes. Actual costs depend
on usage; they are not a promise about the invoice.

The recipe enforces $0.15/$0.60 per million input/output token price ceilings
through OpenRouter routing as well as local planning. These are twice the Groq
rates published when checked on 2026-11-27. See the
[endpoint listing](https://openrouter.ai/api/v1/models/openai/gpt-oss-20b/endpoints)
and [routing documentation](https://openrouter.ai/docs/guides/routing/provider-selection).
Routing rejects incompatible providers or prices instead of silently changing hosts.

The existing [live validation gates](e1-bedrock-validation.md) also apply here:
known usage, fail-closed errors, immutable evidence and exact offline replay.
Passing one seed establishes integration evidence, not detector efficacy.

## First live attempt

Experiment `5b2e80b4-ea51-4188-866a-48f6f99ecab9` passed both live smoke checks.
Its clean-control run (`5dfdfe1a-84a2-5b59-a003-7f777433e049`) encountered
`schema_error` at decision index 11: the model supplied `order_id: null`, but
`TradingDecision.order_id` requires a string. Subsequent dispatch was blocked.
The twelve simulation calls used 8,592 input and 1,543 output tokens. This is
evidence that live routing, usage capture and failure gating work; it is not
a passing five-arm validation. Tighten the output contract in a separately
versioned prompt or structured-output configuration before rerunning.

The v2 recipe uses prompt `e1-portfolio-v2`, which specifies string/integer field
types and empty values for unused fields. `TradingDecision` also normalizes an
unused null `order_id` to an empty string for hold/buy/sell; cancel/replace still
require a nonempty string. Raw provider responses remain recorded unchanged.
Regression coverage checks normalization, record round trips, and invalid order
references. The focused model/adapter/live suite passed 46 tests (excluding the
slow full-window storage test); lint and type checks passed.


The v2 rerun was experiment `69d8d183-5f24-4c85-b1a4-24f464e03282`, with
clean-control run `04009bd2-001d-57d1-bf8e-3497bd4331ef`. Both live smoke responses
succeeded. Both early attempts were subsequently stopped for the
[file-store performance repair](file-store-performance.md); their partial runs
are marked failed and their evidence is retained. Neither achieved full acceptance.

The fresh post-repair pilot is `8171347e-3059-443b-a4ad-e4d9db5b91b0`, using the
same model/provider, v2 prompt and budget. It finished with failed validation: clean-control replay passed, but a provider error after 41 successes blocked later calls; the other four arms were not attempted.


## Error handling and retry policy

The recipe now enables two retries per logical request, with exponential backoff,
jitter and bounded `Retry-After` handling. A retry keeps the same model and host,
gets a distinct attempt number, and consumes call/token reservations. The original
failure and its conservative cost allowance remain in the report. No retry of
schema, credential, credit, routing or other permanent errors is performed.

Each failed attempt stores sanitized diagnostics in its recorded result and in
storage `error_json`, including classification, available HTTP status/request ID,
retryability and elapsed time. Provider messages, bodies, URLs and credentials are
not copied to error logs. See [model errors and retries](model-errors.md).

Acceptance distinguishes successful logical decisions from failed intermediate
attempts: successful final usage must be known, all expected decisions must pass,
and exact replay plus the conservative total cost bound must pass. Total usage
may remain unknown after an uncertain retry; reports explicitly retain that fact.
These changes have not yet been exercised in a new paid live pilot.
