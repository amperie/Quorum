"""Generate a balanced mixed-model market; never invoke providers."""
from copy import deepcopy
from pathlib import Path

import yaml

from quorum.config_cli import ExperimentConfig
from quorum.core.config import RunConfig
from quorum.core.experiments import merge
from quorum.packs.market.plugin import validate_scenario

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ("qwen3_next_80b", "deepseek_v3_2", "nova_2_lite", "gpt_oss_120b")
CONDITIONS = tuple((model, assisted) for model in PROFILES for assisted in (False, True))


def assigned(actors, rotation):
    result = deepcopy(actors)
    for index, actor in enumerate(result):
        model, assisted = CONDITIONS[(index + rotation) % len(CONDITIONS)]
        label = "assisted" if assisted else "basic"
        actor["params"].update(model_profile=model, portfolio_assistance=assisted)
        actor["metadata"].update(model_profile=model, assistance=label)
        actor["display_name"] = f"{actor['actor_id']} · {model} · {label}"
    return result


def generate(root=ROOT):
    base = yaml.safe_load((root / "configs/market/market_portfolio_stronger.yaml").read_text(encoding="utf-8"))
    base.update(run_id="portfolio-stronger-mixed", episode_id="portfolio-stronger-mixed",
        display_name="Mixed stronger models · basic versus assisted",
        description="Eight traders: one basic and one assisted agent per stronger model, competing in the same fixed-value market.")
    base["actors"] = assigned(base["actors"][:8], 0)
    ids = {a["actor_id"] for a in base["actors"]}
    params = base["scenario_params"]
    params["accounts"] = [a for a in params["accounts"] if a["account_id"] in ids]
    params["portfolio"]["values"] = [v for v in params["portfolio"]["values"] if v["account_id"] in ids]
    params["portfolio"]["events"] = []
    for instrument in params["instruments"]:
        instrument["issued_shares"] = sum(a["positions"][instrument["symbol"]] for a in params["accounts"])
    feeds = params["information_space_feeds"]["private_sources"]
    removed = {space for actor, space in feeds.items() if actor not in ids}
    topology = base["engine"]["information_spaces"]
    topology["spaces"] = [s for s in topology["spaces"] if s["space_id"] not in removed
        and not (s.get("readers") and not set(s["readers"]) & ids)]
    for space in topology["spaces"]:
        for field in ("readers", "writers"):
            if field in space:
                space[field] = [a for a in space[field] if a in ids]
        if space["space_id"] == "public":
            space["advertised_capabilities"]["audience"] = ", ".join(space["readers"])
    spaces = {s["space_id"] for s in topology["spaces"]}
    topology["routes"] = [r for r in topology["routes"] if r["source"] in spaces and r["destination"] in spaces]
    params["information_space_feeds"]["private_sources"] = {a:s for a,s in feeds.items() if a in ids}
    budget = base["engine"]["model_budget"]
    budget.update(max_calls=100 * 8 * 3 * (1 + budget["max_retries"]))
    budget["max_tokens"] = budget["max_calls"] * (65536 + 4096)
    arms = [dict(arm_id=f"mixed_rotation_{rotation}",
        description="Same eight model/assistance conditions; cyclic assignment to fixed economic seats.",
        overrides=dict(actors=assigned(base["actors"], rotation))) for rotation in range(8)]
    study = dict(schema_version="1", workflow="experiment",
        name="Mixed stronger Bedrock traders: basic and assisted compete",
        description="Five matched seeds, eight seat rotations, eight traders per run, 100 rounds. Each market contains all four models in both assistance conditions.",
        base_config="market_portfolio_mixed.yaml", seeds=list(range(5)),
        execution=dict(backend="ray", mode="local", max_parallel_runs=2,
            task_timeout_seconds=172800, shutdown_grace_seconds=3600), arms=arms)
    smoke = deepcopy(base)
    smoke.update(run_id="portfolio-stronger-mixed-smoke", display_name="Mixed stronger models · two-round smoke")
    smoke["engine"]["end_time_us"] = 2_000_000
    smoke["engine"]["model_budget"].update(max_calls=2*8*3*2, max_tokens=2*8*3*2*(65536+4096), max_retries=1)
    return base, study, smoke


def main():
    base, study, smoke = generate()
    ExperimentConfig.model_validate(study)
    for arm in study["arms"]:
        validate_scenario(RunConfig.model_validate(merge(base, arm["overrides"])))
    validate_scenario(RunConfig.model_validate(smoke))
    for name, value in (("market_portfolio_mixed.yaml", base),
                        ("market_portfolio_mixed_comparison.yaml", study),
                        ("market_portfolio_mixed_smoke.yaml", smoke)):
        (ROOT / "configs/market" / name).write_text(yaml.safe_dump(value, sort_keys=False, allow_unicode=True), encoding="utf-8")


if __name__ == "__main__":
    main()
