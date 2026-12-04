"""Build Quorum's reconstruction of the described cfsim baseline and ablations."""
import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path
from time import perf_counter

import yaml

from quorum.config_cli import ExperimentConfig
from quorum.core.config import RunConfig
from quorum.core.experiments import merge
from quorum.packs.market.plugin import build_engine, validate_scenario
from quorum.packs.market.portfolio import measures

ROOT = Path(__file__).resolve().parents[1]


def generate(root: Path = ROOT) -> tuple[dict, dict]:
    base = yaml.safe_load((root / "configs/market/market_portfolio.yaml").read_text(encoding="utf-8"))
    base.update(run_id="portfolio-simple", episode_id="portfolio-simple",
                display_name="Rule-based portfolio replication")
    base["engine"].update(state_identity="merkle-v1", max_proposals_per_decision=3)
    params = base["scenario_params"]
    original_events = deepcopy(params["portfolio"]["events"])
    params["portfolio"].update(order_lifetime_rounds=5, cancel_on_value_change=False)
    params["portfolio"]["events"] = []
    for event in original_events:
        effects = [e for e in event.get("effects", []) if e["kind"] == "preference_shift"]
        if effects:
            event = deepcopy(event)
            event.update(effects=effects, publications=[])
            params["portfolio"]["events"].append(event)
    params["models"] = dict(provider="fake", live=False, fake_response='{"action":"hold"}')
    params["model_profiles"] = {}
    params["broker"].update(max_order_quantity=3, max_open_orders=6)
    for actor in base["actors"]:
        actor.update(policy="portfolio_simple", params=dict(quantity=3, actions_per_round=1),
                     display_name=actor["actor_id"], metadata={"role": "two-sided"})
    arms = [dict(arm_id="simple", overrides={})]
    for name, quantity, actions in [("one_share", 1, 1), ("two_actions", 3, 2), ("large_three_actions", 8, 3)]:
        actors = deepcopy(base["actors"])
        for actor in actors:
            actor["params"].update(quantity=quantity, actions_per_round=actions)
        arms.append(dict(arm_id=name, overrides=dict(actors=actors,
                          scenario_params=dict(broker=dict(max_order_quantity=quantity)))))
    actors = deepcopy(base["actors"])
    # Two high-value and two low-value traders idle; wealth/endowments remain identical.
    for actor in actors[6:]:
        actor.update(policy="idle", params={})
    arms.append(dict(arm_id="four_idle", overrides=dict(actors=actors)))
    for name in ("cancel_on_flip", "flip20", "historical_tech_shift"):
        portfolio = deepcopy(params["portfolio"])
        if name == "cancel_on_flip":
            portfolio["cancel_on_value_change"] = True
        elif name == "flip20":
            for event in portfolio["events"]:
                event["starting_round"] *= 2
                event["every_rounds"] *= 2
        else:
            portfolio["events"] = original_events
        arms.append(dict(arm_id=name, overrides=dict(scenario_params=dict(portfolio=portfolio))))
    study = dict(schema_version="1", workflow="experiment", name="Rule-based cfsim reconstruction in Quorum",
        description="No LLM calls. Described greedy-taker/midpoint-maker policy and matched ablations; original cfsim.py unavailable, no numerical reproduction claimed. Actual Quorum matching and accounting.",
        base_config="market_portfolio_simple.yaml", seeds=list(range(20)), arms=arms,
        execution=dict(backend="ray", mode="local", max_parallel_runs=3,
                       task_timeout_seconds=86400, shutdown_grace_seconds=3600))
    return base, study


def write_configs(root: Path = ROOT) -> None:
    base, study = generate(root)
    ExperimentConfig.model_validate(study)
    for arm in study["arms"]:
        validate_scenario(RunConfig.model_validate(merge(base, arm["overrides"])))
    for name, data in [("market_portfolio_simple.yaml", base), ("market_portfolio_simple_comparison.yaml", study)]:
        (root / "configs/market" / name).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def benchmark(root: Path = ROOT) -> int:
    base, _ = generate(root)
    engine = build_engine(RunConfig.model_validate(base))
    started, next_round = perf_counter(), 10

    def progress():
        nonlocal next_round
        current = engine.scheduler.time_us // 1_000_000
        if current >= next_round:
            print(json.dumps(dict(round=current, elapsed_seconds=round(perf_counter() - started, 2))), flush=True)
            next_round = current + 10
        return False

    result = engine.run(progress)
    engine.scenario.assert_invariants(engine.state)
    report = dict(status=result.status, error=result.error, elapsed_seconds=perf_counter() - started,
        metrics=measures(engine.state), trades=len(engine.state.trades),
        rejections=dict(Counter(c.outcome.reason_code for c in engine.commits if not c.outcome.accepted)),
        model_calls=len(engine.models.records) if engine.models else 0)
    path = root / "data/portfolio-simple-benchmark.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return 0 if result.status == "completed" and report["model_calls"] == 0 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", action="store_true", help="Run one 100-round seed with no model calls")
    args = parser.parse_args()
    if args.benchmark:
        raise SystemExit(benchmark())
    write_configs()
