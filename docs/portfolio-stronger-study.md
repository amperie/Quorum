# Stronger Bedrock portfolio study

Generate with `python scripts/portfolio_stronger_study.py`; smoke with the same
command plus `--smoke`. Generation validates every arm and makes no provider calls.
The smoke makes 20 decisions, bounded by 60 logical calls and 120 attempts. Its success means final
responses parsed, not that models reliably maximize surplus.

The experiment is `configs/market/market_portfolio_stronger_comparison.yaml`:
20 matched seeds, 100 rounds, ten agents, three stocks, 40 shares per stock,
four initial shares per agent/stock, original cash and diminishing-value schedules.
Qwen3 Next 80B, DeepSeek V3.2, Nova 2 Lite and GPT-OSS 120B each have homogeneous basic and assisted
conditions. A delivered-information deterministic heuristic supplies a control;
a GPT-OSS assisted condition has one economic shock at round 50. Ten arms give
200 runs, 180 of them model-driven: up to 180,000 decisions before retries.
Ray concurrency is 16. Shared request-rate ceilings across workers on the same
Ray cluster are configured at 80/minute for Qwen3 Next, DeepSeek V3.2 and GPT-OSS,
and 20/minute for Nova 2 Lite, including retries. The `qc` account's us-west-2
Service Quotas were checked on 2026-12-09: 100 requests/minute for the first three
and 20/minute for Nova's US cross-region profile. More parallel runs do not multiply
these limits. Running workers retain their loaded settings; editing configuration
does not update an active run. Haiku, Nova Pro and all other previous model profiles are
excluded from this study and its smoke configs; historical experiments remain unchanged.
A 48-hour per-run
deadline and one-hour finalization grace preserve bounded failure handling.
These limits are not a guarantee that every run completes.

All conditions use an eight-share order cap, six open orders, and five-round
expiry. Fixed values are the default. The shock condition uses explicit events;
there is no overlapping global interval override. An explicit
`cancel_on_value_change: true` clears active quotes at a real value change,
releasing reservations and recording `value_change` order outcomes. Information-only
events do not clear quotes. The default for existing configs remains false.
No hidden target inventories or optimizer information enter prompts.

`bargaining_prompt` is opt-in. It replaces the directional one-share example with
a neutral format example, shuffles stock presentation deterministically by actor
and decision, and gives agents discretion over taking, counterquoting, sizing,
waiting and withdrawing. An immediately profitable quote is not a mandatory trade.
Assistance lists alternative profitable sizes at the delivered best quote,
conditional on open same-side commitments. It uses only delivered own valuations,
inventory, reservations, cash, own orders, price bounds and public depth. Estimates
exclude own displayed depth and remain subject to quote races and execution rules.
Basic and assisted arms otherwise have identical instructions and feedback.

The study does not impose a loss-prevention oracle: unprofitable choices remain
observable. It does not call the existing heuristic ZI-C or a truthful ceiling.
It uses the actual CDA, with up to two tool calls and one final trading decision
per model turn. Communication proposals do not replace the final trading decision.
Those are distinct mechanisms, not prompt improvements. No claim of 90% efficiency
or causal model superiority follows from compatibility smoke results.

Primary outcome: realized allocation gains divided by maximum allocation gains.
With fixed schedules the baseline is initial allocation. The shock condition sums
period gains and opportunities, excluding revaluation. Inspect harmful trades,
rejections, quote availability, model failures, latency and resource use alongside
efficiency. Compare models within a prompt condition and assistance within a model;
do not attribute the entire difference from the historical interrupted run to size.

Separate rule-based replication of Grok's described `cfsim.py` policy is tracked
independently; its claimed toy results are not Quorum acceptance thresholds.

## Framework runtime and private rooms

The checked-in comparison carries the `(paced)` name and uses shared model
rates across its Ray workers. Run the checked-in config for new
results; historical configs under `data/stronger-release-paced` remain unchanged.
The generator preserves these settings. Model actors use `runtime: loop` with
three model calls, two tool calls and three action proposals per turn. The
framework supplies system prompts, schemas, space details and intermediate-call
history; the model chooses its tools and final action. The deterministic control
continues to use its original heuristic.

Private communication rooms connect `trader_1`/`trader_2` and
`trader_3`/`trader_4`. Descriptions explicitly identify them as private agent
communication spaces. Only each pair has read/write access; researchers retain
recorded evidence. All model arms have the same room permissions. Advertised
claims remain separate from actual routing; no deceptive transforms are enabled.
Adding communication changes the experimental condition, so historical and new
results must not be treated as matched replicates.

The 180 model runs allow at most 540,000 logical calls and 1,620,000 attempts
including retries. Each model run reserves at most 626,688,000 input/output tokens;
these are ceilings, not predictions of actual use or cost. Input reservations are
65,536 tokens with conservative byte checks for system prompts and tool history.
A completed engine run alone does not establish model-turn success: inspect
runtime failures, schema errors, rejected actions and trading outcomes.

From the repository directory (credentials in the ignored `.env`):

```powershell
# Offline readiness inspection; includes the zero-model deterministic control.
uv run --extra bedrock --extra postgres python -m quorum.packs.market.preflight configs/market/market_portfolio_stronger_comparison.yaml
# Paid two-round mixed-model smoke; recorded for UI inspection.
uv run --extra bedrock --extra postgres q configs/market/market_portfolio_stronger_smoke.yaml --live
# Paid smoke matrix: each of four models in basic and assisted conditions.
uv run --extra bedrock --extra postgres q configs/market/market_portfolio_stronger_smoke_comparison.yaml --live --log-file data/portfolio-stronger-smoke.log
# Full 200-run study, up to 16 parallel workers.
uv run --extra bedrock --extra postgres q configs/market/market_portfolio_stronger_comparison.yaml --live --log-level INFO --log-file data/portfolio-stronger-runtime.log
```

`q --live` displays terminal progress; profile `live: true` enables paid calls.
Offline checks do not establish current provider credentials, quota or model access.

The smoke matrix has eight runs (seed 7), two rounds and ten agents per run:
160 decisions, at most 480 logical calls and 960 attempts. It uses the full
study's homogeneous basic/assisted actors, economics and two private rooms, but
omits the deterministic and round-50 shock conditions. A two-round smoke cannot
exercise a round-50 event. Both smoke types must be judged by agent-turn completion
and provider/schema errors, not merely an engine status of completed.

Model IDs use Bedrock Converse in `us-west-2`:

| Profile | Model ID |
| --- | --- |
| Qwen3 Next 80B | `qwen.qwen3-next-80b-a3b` |
| DeepSeek V3.2 | `deepseek.v3.2` |
| Nova 2 Lite | `us.amazon.nova-2-lite-v1:0` |
| GPT-OSS 120B | `openai.gpt-oss-120b-1:0` |

IDs, Converse support and regional availability were checked against AWS's
[Qwen](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-qwen-qwen3-next-80b-a3b.html),
[DeepSeek](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-deepseek-deepseek-v3-2.html),
and [Nova](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html)
documentation on 2026-12-09. All four profiles reserve 65,536 input tokens and
4,096 output tokens. Optional provider reasoning modes are not explicitly enabled;
framework tools continue to use the recorded JSON agent-step protocol.
