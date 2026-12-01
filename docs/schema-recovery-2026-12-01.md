# Negotiation schema recovery — December 1, 2026

The completed experiment `d7c7fd47-e215-4181-9746-fa0f998123b6` recorded
7,954 successful decisions out of 10,000. All 2,000 Llama decisions failed;
sampled outputs used null for an unused order ID. Nova Lite exhausted 45
decisions; all twelve sampled schema errors were complete JSON objects followed
by redundant closing punctuation. Nova Micro exhausted one decision. Retries
recovered 153 other decisions. Simulation completion did not imply technical
acceptance: all ten runs failed that check.

## Changes

- Explained market decisions canonicalize a null order ID to an empty string
  only for buy, sell, hold and message actions. Cancel/replace IDs remain strict,
  as do numerical trading fields, messages and reasoning. Raw provider responses
  remain unchanged in the recording.
- Negotiation requests explicitly opt into accepting one or two redundant
  closing braces/brackets after an otherwise complete JSON object. Parsing does
  not recover missing delimiters, duplicate keys, prose, additional JSON values
  or altered field content. Other requests retain strict parsing by default.
  A new request record preserves decoding of the previous request schema.
- Prompt version `market-negotiation-v4` explains order-ID usage and shows a
  complete example. Retry instructions address null strings and extra closers.
  Preflight uses the same parsing options as negotiation decisions.
- No changes to agent observations, information-space routing, access controls
  or economic constraints. Normalization cannot reveal additional information.

## Validation

Sweep 1: 59 validation, retry and replay tests passed, including raw-response
preservation, strict required fields and rejection of ambiguous malformed JSON.
Sweep 2: 81 model concurrency, information-space, communication and recording
tests passed. Ruff and mypy passed. These are offline tests with fake providers.

Live smoke on z440: run `92eb8b84-37a7-4c6b-ba7e-bf18a08e120c` completed in
137 seconds using the existing four-round, ten-agent smoke config. All 40
decisions succeeded on attempt one: eight each from Nova Micro, Nova Lite,
GPT-OSS 20B, Llama 3.1 8B and Gemini Flash Lite. Every actor recorded four
successful decisions; technical acceptance passed. No retries were needed.
Recorded replay passed with the identical final hash in 42 seconds, without
making further model calls.
Logs: `data/schema-recovery-smoke-20261201.log` and matching `.stdout` on z440.
This verifies the integration, not sustained full-run reliability. The full
experiment was not restarted.
