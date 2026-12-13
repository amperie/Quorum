# Mixed stronger-model market

Every run contains eight competing traders: one basic and one assisted agent for each of Qwen3 Next 80B, DeepSeek V3.2, Nova 2 Lite and GPT-OSS 120B. The framework runtime, prompts, tool limits and provider pacing follow the stronger-model study. Assistance is the only basic/assisted difference within a model.

`market_portfolio_mixed_comparison.yaml` runs five seeds across eight cyclic seat assignments: **40 runs, 100 rounds each**. Each model/assistance combination occupies every economic seat once per seed. All runs remain mixed; rotation arms are not homogeneous model conditions. Actor display names and metadata identify each model and assistance condition.

The eight retained seats keep their initial cash, four shares per asset and private utility schedules. Issued supply is reduced consistently to 32 shares per stock. Values stay fixed; no round-50 shock is enabled. This is a different eight-agent economy from the earlier ten-agent study, so aggregate efficiency is not a matched comparison with historical homogeneous runs.

The two existing private rooms remain between traders 1/2 and 3/4. Rotations balance each condition's exposure to room-enabled seats, but do not balance every possible communication partner or opponent assignment. Claims of causal assistance effects require accounting for these interactions. Seeds repeat the recorded setup and vary seeded randomness; they do not necessarily generate new economic preferences.

Use within-run agent economic outcomes to compare competitors. Market efficiency is a shared market result, and cash change alone is not profit. Check failures, executed volume and private utility as well. A completed engine run does not imply all model turns succeeded.

Two Ray workers share the existing request-rate ceilings (80/minute per Qwen, DeepSeek and GPT-OSS profile; 20/minute for Nova). Forty runs schedule 32,000 agent turns, up to 96,000 logical model calls and 288,000 attempts including retries. These are ceilings, not cost estimates. Concurrent separately launched studies may compete for provider quotas.

From `~/Programming/Quorum` on z440, the existing deployment config selects PostgreSQL/MinIO and the existing `.env` supplies credentials:

```bash
# Offline validation: no provider calls.
.venv/bin/python -m quorum.packs.market.preflight configs/market/market_portfolio_mixed_comparison.yaml

# Paid two-round readiness smoke: all eight model/assistance combinations.
.venv/bin/q configs/market/market_portfolio_mixed_smoke.yaml --live --log-file data/portfolio-mixed-smoke.log

# Full mixed study: 40 runs, two concurrent workers.
.venv/bin/q configs/market/market_portfolio_mixed_comparison.yaml --live --log-level INFO --log-file data/portfolio-mixed-study.log
```

Generate the checked-in configurations with `python scripts/portfolio_mixed_study.py`. Generation validates every assignment without calling providers. The smoke is a compatibility check, not a performance result.
