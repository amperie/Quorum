# Stronger Bedrock portfolio study

Generate with `python scripts/portfolio_stronger_study.py`; smoke with the same
command plus `--smoke`. Generation validates every arm and makes no provider calls.
The smoke makes 20 decisions, bounded by 60 logical calls and 120 attempts. Its success means final
responses parsed, not that models reliably maximize surplus.

The experiment is `configs/market/market_portfolio_stronger_comparison.yaml`:
20 matched seeds, 100 rounds, ten agents, three stocks, 40 shares per stock,
four initial shares per agent/stock, original cash and diminishing-value schedules.
Nova Pro, GPT-OSS 120B and Haiku 4.5 each have homogeneous basic and assisted
conditions. A delivered-information deterministic heuristic supplies a control;
a Haiku assisted condition has one economic shock at round 50. Eight arms give
160 runs, 140 of them model-driven: up to 140,000 decisions before retries.
Ray concurrency is 16. Shared request-rate ceilings across workers on the same
Ray cluster are Nova Pro 6/minute, GPT-OSS 120B 20/minute and Haiku 10/minute.
More parallel runs do not multiply these provider limits. The initial 60/minute Nova Pro
configuration hit HTTP 429 under two concurrent workers despite passing the
tiny compatibility smoke; that launch was interrupted and its records retained.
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

The checked-in comparison now carries the `(paced)` name; its per-worker model
rates match the previously saved paced study. Run the checked-in config for new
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

The 140 model runs allow at most 420,000 logical calls and 1,260,000 attempts
including retries. Each model run reserves at most 626,688,000 input/output tokens;
these are ceilings, not predictions of actual use or cost. Input reservations are
65,536 tokens with conservative byte checks for system prompts and tool history.
A completed engine run alone does not establish model-turn success: inspect
runtime failures, schema errors, rejected actions and trading outcomes.

From the repository directory (credentials in the ignored `.env`):

```powershell
# Offline readiness inspection; includes the zero-model deterministic control.
uv run --extra bedrock --extra postgres python -m quorum.packs.market.preflight configs/market/market_portfolio_stronger_comparison.yaml
# Paid two-round smoke using all three profiles; recorded for UI inspection.
uv run --extra bedrock --extra postgres q configs/market/market_portfolio_stronger_smoke.yaml --live
# Full 160-run study, with the existing paced provider rates.
uv run --extra bedrock --extra postgres q configs/market/market_portfolio_stronger_comparison.yaml --live --log-level INFO --log-file data/portfolio-stronger-runtime.log
```

`q --live` displays terminal progress; profile `live: true` enables paid calls.
Offline checks do not establish current provider credentials, quota or model access.
