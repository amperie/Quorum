"""Generate matched Bedrock conditions and run a bounded live compatibility smoke."""
import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

import yaml
from dotenv import load_dotenv

from quorum.core.config import RunConfig
from quorum.core.models import final_attempts
from quorum.packs.market.plugin import build_engine, validate_scenario
from quorum.packs.market.portfolio import measures
from quorum.packs.market.study_runtime import configure_runtime

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {
    "qwen3_next_80b": ("qwen.qwen3-next-80b-a3b", 4096),
    "deepseek_v3_2": ("deepseek.v3.2", 4096),
    "nova_2_lite": ("us.amazon.nova-2-lite-v1:0", 4096),
    "gpt_oss_120b": ("openai.gpt-oss-120b-1:0", 4096),
}
HABITS = (
    "Maximize your own cash plus portfolio utility. Compare every stock on each decision. "
    "You choose your trading strategy, price, size and timing. A profitable displayed offer "
    "is an option, not an obligation: weigh immediate execution against the chance and cost "
    "of obtaining better terms. You may take a quote, post a counterquote, split a desired "
    "trade over decisions, revise an order, withdraw or wait. A bid above your marginal "
    "selling value offers a potential sale; an ask below your marginal buying value offers "
    "a potential purchase. Compare gains across feasible sizes using each share's value, "
    "cash, reservations and visible depth. There is no prescribed one-share size, fair "
    "midpoint, mandatory trade, or preferred buy/sell direction. Consider the risk of stale "
    "orders and the finite remaining time. Providing a quote can attract a counterparty, "
    "but waiting for better terms risks no execution. Quotes are public; you cannot direct "
    "a trade or assume another trader accepts a proposed bargain. "
    "Holding is valid; activity alone earns nothing. "
    "Do not infer a target inventory from other traders' unknown preferences."
)


def generate(root: Path = ROOT) -> tuple[dict, dict]:
    base = yaml.safe_load((root / "configs/market/market_portfolio.yaml").read_text(encoding="utf-8"))
    base.update(run_id="portfolio-stronger", episode_id="portfolio-stronger",
                display_name="Fixed-value Bedrock portfolio market")
    base["engine"].update(state_identity="merkle-v1", end_time_us=100_000_000)
    base["engine"]["model_budget"].update(max_calls=3000, max_tokens=61_440_000,
        max_concurrency=4, timeout_seconds=120, max_retries=2, stop_on_error=False)
    params = base["scenario_params"]
    shocks = deepcopy(params["portfolio"]["events"])
    params["portfolio"].update(events=[], order_lifetime_rounds=5, cancel_on_value_change=True)
    params["broker"].update(max_order_quantity=8, max_open_orders=6)
    params["exchange"]["reject_outside_collar"] = True
    params["model_profiles"] = {name: dict(provider="bedrock", model=model, live=True,
        aws_region="us-west-2", input_token_limit=16384, max_output_tokens=tokens,
        requests_per_minute=20 if name == "nova_2_lite" else 80)
        for name, (model, tokens) in PROFILES.items()}
    for actor in base["actors"]:
        actor["params"].update(quantity=8, model_profile="gpt_oss_120b", portfolio_assistance=False,
                               feedback_memory=True, bargaining_prompt=True, instruction=HABITS)
        actor["metadata"]["model_profile"] = "gpt_oss_120b"
        actor["display_name"] = actor["actor_id"]
    configure_runtime(base, (("trader_1", "trader_2"), ("trader_3", "trader_4")))
    arms = []
    for profile in PROFILES:
        for assisted in (False, True):
            actors = deepcopy(base["actors"])
            for actor in actors:
                actor["params"].update(model_profile=profile, portfolio_assistance=assisted)
                actor["metadata"]["model_profile"] = profile
            arms.append(dict(arm_id=f"{profile}_{'assisted' if assisted else 'basic'}",
                             overrides=dict(actors=actors)))
    actors = deepcopy(base["actors"])
    for actor in actors:
        actor.update(policy="portfolio", params=dict(quantity=8), metadata={"role": "two-sided"})
    arms.append(dict(arm_id="deterministic", description="Delivered-information trading heuristic; not an oracle or ZI-C.",
                     overrides=dict(actors=actors)))
    portfolio = deepcopy(params["portfolio"])
    # One change at round 50. Later reversal is outside this 100-round experiment.
    rotation = next(e for e in shocks if e["event_id"] == "rotation")
    rotation.pop("every_rounds", None)
    rotation.pop("starting_round", None)
    rotation["at_round"] = 50
    portfolio["events"] = [rotation]
    assisted = next(arm for arm in arms if arm["arm_id"] == "gpt_oss_120b_assisted")
    arms.append(dict(arm_id="gpt_oss_120b_assisted_shock50", overrides=dict(
        actors=deepcopy(assisted["overrides"]["actors"]), scenario_params=dict(portfolio=portfolio))))
    study = dict(schema_version="1", workflow="experiment", name="Stronger Bedrock traders: fixed values and assistance (paced)",
        description="20 matched seeds; homogeneous models, basic/assisted prompts, delivered-information heuristic, and one round-50 adaptation condition. No optimum inventories are revealed.",
        base_config="market_portfolio_stronger.yaml", seeds=list(range(20)),
        execution=dict(backend="ray", mode="local", max_parallel_runs=16,
                       task_timeout_seconds=172800, shutdown_grace_seconds=3600), arms=arms)
    return base, study


def write_configs(root: Path = ROOT) -> None:
    base, study = generate(root)
    from quorum.config_cli import ExperimentConfig
    from quorum.core.experiments import merge
    ExperimentConfig.model_validate(study)
    for arm in study["arms"]:
        validate_scenario(RunConfig.model_validate(merge(base, arm["overrides"])))
    for name, data in [("market_portfolio_stronger.yaml", base), ("market_portfolio_stronger_comparison.yaml", study),
                       ("market_portfolio_stronger_smoke.yaml", smoke_config(base)),
                       ("market_portfolio_stronger_smoke_comparison.yaml", smoke_comparison(study))]:
        (root / "configs/market" / name).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def smoke_config(base: dict) -> dict:
    base = deepcopy(base)
    base.update(run_id="portfolio-stronger-runtime-smoke", display_name="Stronger Bedrock runtime smoke")
    base["engine"].update(end_time_us=2_000_000)
    base["engine"]["model_budget"].update(max_calls=120, max_tokens=8_355_840, max_retries=1)
    # Two decisions per trader exercise posting and reacting to the first round's quotes.
    for index, actor in enumerate(base["actors"]):
        profile = list(PROFILES)[index % len(PROFILES)]
        actor["params"].update(model_profile=profile, portfolio_assistance=True)
        actor["metadata"]["model_profile"] = profile
    return base


def smoke_comparison(study: dict) -> dict:
    """Exercise each homogeneous model/prompt condition with two recorded rounds."""
    smoke = deepcopy(study)
    smoke.update(name="Four-model Bedrock compatibility smoke (basic and assisted)", seeds=[7],
                 description="Two rounds per model/prompt condition; bounded compatibility check, not an efficiency result.",
                 base_config="market_portfolio_stronger_smoke.yaml")
    smoke["arms"] = [deepcopy(arm) for arm in study["arms"]
                     if arm["arm_id"] not in {"deterministic", "gpt_oss_120b_assisted_shock50"}]
    return smoke


def smoke(root: Path = ROOT) -> int:
    load_dotenv(root / ".env", override=False)
    base = smoke_config(generate(root)[0])
    engine = build_engine(RunConfig.model_validate(base))
    result = engine.run()
    records = final_attempts(engine.models.records)
    turns = [e.payload for e in engine.events if e.kind == "core.agent_turn"]
    summary = dict(status=result.status, error=result.error, attempts=len(engine.models.records),
        decisions=len(turns), logical_calls=len(records),
        turn_statuses=dict(Counter(t.status for t in turns)), models={model: dict(Counter(r.result.status for r in records if r.request.model == model))
            for model, _ in PROFILES.values()},
        actions=dict(Counter(c.command.kind for c in engine.commits
            if c.command.kind in {"market.submit", "market.cancel", "market.replace", "space.write"})),
        failed_outputs=[dict(model=r.request.model, status=r.result.status, text=r.result.raw_text)
                        for r in engine.models.records if r.result.status != "success"],
        rejections=dict(Counter(c.outcome.reason_code for c in engine.commits if not c.outcome.accepted)),
        metrics=measures(engine.state), trades=len(engine.state.trades))
    path = root / "data/portfolio-stronger-smoke.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if result.status == "completed" and len(turns) == 20 and all(t.status == "finished" for t in turns) and all(r.result.status == "success" for r in records) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Make at most 120 paid attempts; never launch the study")
    args = parser.parse_args()
    if args.smoke:
        raise SystemExit(smoke())
    write_configs()
