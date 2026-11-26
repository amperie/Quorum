# Quorum

A deterministic agent simulation framework with a synthetic equity-market pack and a controlled rumor/intervention experiment.

The framework and market implementation are built and tested. E1 supports scripted and model-driven targets, an oracle hold, a keyword baseline and an optional model judge. **Final acceptance is pending the required live-provider pilot.** Fake-model results do not establish live model susceptibility.

## Start

Install Python 3.12 and uv, then clone [amperie/Quorum](https://github.com/amperie/Quorum) and open its directory. The verified environment uses Python 3.12.10 with dependencies pinned in uv.lock.

```powershell
uv sync --locked
uv run --locked python -m quorum run --config configs/toy.yaml --output runs/toy
uv run --locked python -m quorum replay --run runs/toy
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked mypy src
```

## Run the market or E1

```powershell
uv run --locked python -m quorum run --config configs/market/market_full.yaml --output runs/full
uv run --locked python -m quorum replay --run runs/full
uv run --locked python -m quorum experiment --config configs/e1/e1_scripted.yaml --seeds 0:10 --output runs/e1
uv run --locked python -m quorum report --experiment runs/e1
```

For the fake model pilot, use `scripts/run_e1_pilot.py --config configs/e1/e1_llm.yaml --start 0 --end 10 --workers 4 --output runs/e1-fake` under `uv run --locked python`. This runs ten seeds across all five arms and retains each outcome.

Existing output directories are never overwritten. Replay requires matching source/runtime/dependency fingerprints. Model profiles are explicitly fake by default; live calls require configured provider/model, endpoint, environment credential and budgets.

The current offline tests have 421 passing cases across the recorded verification commands, including 43 end-to-end cases. See [end-to-end commands and coverage](end-to-end-tests.md) and [verified E1 results](reports/e1-e2e-results.md); the complete E1 paired tests took about 30 minutes on the verified host. Every accepted milestone records two bug sweeps and acceptance evidence. Earlier source revisions also passed installed-wheel execution and replay; the latest fixes pass the full suite and focused network-disabled recall replays. The ten-seed fake pilot completed all 50 arms with zero model errors; full-market replay verified all 1,400 commits.

The market includes price/time matching, finite cash/inventory, reservations, IOC/FOK/DAY/GTC and protected market orders, stops/post-only, auctions/sessions/halts, maker/taker fees, delayed settlement, multiple assets, corporate actions, funded margin/stock lending, recalls and explicit default. Every financial transition reconciles balanced journals.

This is a configurable synthetic market, not a calibrated replica of a venue or jurisdiction. Statistical diagnostics and experiment outcomes are separate from software correctness. Multivenue routing, derivatives/FX, reverse splits and snapshot resume are outside scope.

Documentation: [configuration/CLI](config-reference.md), [agent and pack API](agent-api.md), [market policies/feeds](market-agents.md), [requirements/evidence](traceability.md), [milestone progress](progress.md), and [reports](reports/).

This draft is prepared for the requested final README replacement; publish it at the repository root with adjusted links after final acceptance.
