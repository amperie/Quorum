# Model failure fixes — 2026-12-09

The stopped portfolio runs showed two workers independently pacing the same
provider model, valid final decisions rejected for explanations longer than 400
characters, and looping turns exceeding their context budget after space reads.
The recorded Haiku basic run made 484 `read_space` calls; its private feed already
limited terminal order history, so order compaction alone was not a sufficient fix.

## Changes

- Ray launches with paced live profiles inject one named, zero-CPU quota actor
  into every worker. The actor is shared across coordinators on the same cluster
  and separates provider/model/account routing keys. If aliases specify different
  RPM values for one key, the lowest observed value wins for that actor's lifetime.
- Admission is checked at dispatch, without reserving a queue of future slots.
  HTTP 429, typed rate-limit errors, and Bedrock throttling extend a shared cooldown
  and double spacing for five minutes, up to 16 times configured spacing.
  `Retry-After` is respected when longer. Waiters recheck the cooldown; unavailable
  coordination fails closed rather than dispatching without admission.
- Existing call deadlines and retry limits still apply. No unlimited retries or
  extra paid attempts were introduced. Serial runs share pacing within one
  process; separate clusters/processes and unrelated applications do not share
  this limiter. It cannot guarantee absence of provider token-quota failures.
- Market explanation brevity is guidance. Longer strings remain intact in model
  evidence and no longer invalidate otherwise valid final decisions. Action,
  type, permission, risk, and output-token validation remain enforced.
- `read_space` defaults to the newest delivered item and exposes explicit
  pagination, item counts, and continuation offsets. Permissions and the frozen
  observation boundary still apply. Loop tool outputs are parsed into their
  prompt representation once, avoiding double JSON-string escaping; the full
  recorded tool result is unchanged.
- Market prompt projection includes all active/pending/dormant orders and at most
  six terminal orders, with omission counts. Private values and account constraints
  are retained. The original delivered observations remain available as evidence.

These are changes to new runs, not a repair of previously recorded results.
Updated prompt/tool contracts are covered by the existing implementation provenance
checks; replay old runs with their recorded code version.

## Validation scope

Two sweeps cover accounting and context correctness, then concurrency, cooldowns,
deadlines, limiter loss, permissions, and replay. Fake-provider regressions exercise
single-call and looping agents with 1,000 terminal orders and explanations exceeding
400 characters. A large, quote-heavy space-history regression checks paginated
reads, final-turn completion, permissions, and exact tool/model replay.

Local real-Ray tests check cross-worker quota sharing, worker evidence transfer,
and scenario execution/replay. No paid calls or z440 deployment are part of this
validation. The next live check should be a bounded smoke, not an unattended study.

The focused sweep passed 66 tests; provider/retry/concurrency checks passed 77;
the final end-to-end/regression batch passed 61, including real local Ray. A
source-fingerprint check correctly rejected an earlier test run when formatting
changed code during evidence transfer; the full batch passed with source edits
frozen. The sweeps also corrected one-second timeout rounding, preserved provider
timeout exception types, and aligned live elapsed/provider timing on the same
high-resolution clock for Windows.
