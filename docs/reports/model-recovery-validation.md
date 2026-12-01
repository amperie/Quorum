# Model recovery validation — 2026-11-30

Implementation: `6ecafc4` on main. Validation host: z440.lan.

The previous ten-run batch was already stopped when remediation began. Its log
confirmed coordinator shutdown and no experiment workers remained. Available raw
recordings were copied to `data/recovery-88e839b4` on z440 before investigation.

## Findings and changes

- The outer timeout competed with transport timeouts. The negotiation configs now
  allow 120 seconds for the adapter plus 30 seconds of outer grace.
- GPT-OSS returned quoted numeric fields, an empty price, and sometimes no text
  after consuming 2048 output tokens. Its output allowance is now 4096 tokens.
- All gateway prompts begin with `Respond only in JSON!!`. Numeric/positive-price
  instructions remain explicit. Invalid responses are never silently coerced.
- Transient errors and schema failures allow two bounded retries. Schema repair
  adds a fixed formatting instruction to the same authorized information only.
- Exhausted ordinary failures affect a decision, not the whole run. An ambiguous
  in-flight timeout blocks its actor for the run; other actors continue. No new
  request overlaps that actor's possibly still-running request.
- Attempts are recorded, charged, and replayed. The full experiment caps attempts
  at 3000 per run, including retries; failures still affect technical acceptance.

## Two bug sweeps

1. Reviewed serial/concurrent admission, retry budgets, schema repair, transport
   grace, actor isolation, and deterministic replay. Core suite: 77 passed.
2. Reviewed market/E1 integration, information-space isolation, configuration
   dimensions, and recording/replay. Combined suite: 118 passed. After final prompt
   edits, 34 focused checks passed; the standalone market suite also passed (15).
   Ruff, mypy (134 source files), and diff checks passed.

## Real-model parallel smoke

Experiment: `4b252392-66ca-4434-a7f9-e3a23e8e5e65`.
Ten local Ray workers, seeds 0–9, two rounds, ten agents per run. The temporary
`data/negotiation-recovery-smoke.yaml` on z440 inherits the full experiment's
per-worker rate limits and overrides the horizon to 2,000,000 microseconds,
max_calls to 60, and max_tokens to 1,228,800 per run.

| Model | Successful final decisions | Additional attempts |
| --- | ---: | ---: |
| Nova Micro | 40 | 0 |
| Nova Lite | 40 | 0 |
| GPT-OSS 20B | 40 | 1 schema repair |
| Llama 3.1 8B | 40 | 0 |
| Gemini 2.5 Flash Lite | 40 | 0 |

All ten runs passed technical acceptance. There were 201 attempts for 200 final
decisions, zero timeouts, zero skipped decisions, and zero policy rejections.
The GPT-OSS buyer in seed 2 recovered on attempt two. Recorded usage was 221,095
input tokens and 34,411 output tokens, including the failed attempt.

Detailed verification is saved on z440 in
`data/negotiation-recovery-verification.json`; logs and result JSON share the
`data/negotiation-recovery-smoke` prefix. The full experiment was not restarted,
at the user's request. This short smoke verifies startup concurrency and a live
schema-recovery path, not sustained quotas or reliability across 100 rounds.
