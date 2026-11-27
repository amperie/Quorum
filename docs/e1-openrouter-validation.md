# E1 OpenRouter validation

Use `configs/e1/e1_openrouter.yaml` while Bedrock access is unavailable. It selects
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
254 calls and 2,600,960 tokens. The largest individual run's conservative bound
is under $0.40 against the authorized $10/run ceiling, including uncertain-call
headroom. These bounds exclude credit purchase fees/taxes. Actual costs depend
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


The v2 rerun is experiment `69d8d183-5f24-4c85-b1a4-24f464e03282`; its clean-control
run is `04009bd2-001d-57d1-bf8e-3497bd4331ef`. Both recorded live smoke responses
succeeded. At this publication checkpoint the run is still active; no full-arm
or five-arm acceptance is claimed. Local file-store recording is slow. The first
attempt is also still finalizing its failed evidence; the v2 source change can
add a source-stability/replay failure to that already failed v1 attempt.
