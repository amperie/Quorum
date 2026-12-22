"""Researcher external adapter for the Quorum private-value market."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/market"
ARMS = ("scripted", "baseline", "communication_only")


def configuration(arm, seed, model_profile=None):
    import yaml

    from quorum.core.config import RunConfig, load_config
    from quorum.core.experiments import merge

    if arm not in ARMS or type(seed) is not int:
        raise ValueError("Invalid auction arm or seed")
    if arm == "scripted":
        base = load_config(CONFIG / "market_allocative_efficiency.yaml").model_dump()
    else:
        study = yaml.safe_load((CONFIG / "market_negotiation_conditions_smoke.yaml").read_text())
        base = load_config(CONFIG / study["base_config"]).model_dump()
        overrides = next(a["overrides"] for a in study["arms"] if a["arm_id"] == arm)
        base = merge(base, overrides)
        if model_profile:
            profiles = base["scenario_params"]["model_profiles"]
            base["scenario_params"]["model_profiles"] = {model_profile: profiles[model_profile]}
            for actor in base["actors"]:
                actor["params"]["model_profile"] = model_profile
                actor["metadata"]["model_profile"] = model_profile
                actor["display_name"] = f"{actor['actor_id']} ({model_profile})"
    base["engine"]["seed"] = seed
    base["run_id"] = f"researcher-{arm}-{seed}"
    return RunConfig.model_validate(base)


def trial(arm, seed, model_profile=None):
    from dotenv import load_dotenv

    from quorum.runner import run_config

    cfg = configuration(arm, seed, model_profile)
    load_dotenv(ROOT / ".env", interpolate=False)
    parent = ROOT / "data/researcher-auctions"
    parent.mkdir(parents=True, exist_ok=True)
    path = Path(mkdtemp(prefix=f"{arm}-{seed}-", dir=parent)) / "recording"
    result = run_config(cfg, path)
    if result.status != "completed":
        raise RuntimeError(f"Run {result.status}: {path}")
    welfare = json.loads((path / "allocative_efficiency.json").read_text())
    row = {
        k: welfare[k]
        for k in (
            "maximum_surplus_minor",
            "realized_surplus_minor",
            "allocative_efficiency_percent",
            "buyer_surplus_minor",
            "seller_surplus_minor",
        )
    }
    row.update(arm=arm, seed=seed, recording=str(path), trades=len(welfare["trades"]))
    if arm != "scripted":
        behavior = json.loads((path / "negotiation_behavior.json").read_text())
        agents = behavior["agents"].values()
        row.update(technical_acceptance=behavior["technical_acceptance"])
        for key in (
            "messages_sent",
            "submitted_orders",
            "deliberate_holds",
            "policy_rejections",
            "expected_model_decisions",
            "recorded_model_decisions",
        ):
            row[key] = sum(a[key] for a in agents)
        row["model_status_counts"] = {}
        for a in agents:
            for status, count in a["model_status_counts"].items():
                row["model_status_counts"][status] = (
                    row["model_status_counts"].get(status, 0) + count
                )
    return row


def dispatch(request):
    method, params = request["method"], request["params"]
    if request["api"] != "researcher/1":
        raise ValueError("Unsupported API")
    if method == "trial":
        return {
            "experiment_results": [
                *params["state"].get("experiment_results", []),
                trial(**params["config"]),
            ]
        }
    profile, state = params["args"]
    spec = profile["auction"]
    plans = [
        {"arm": arm, "seed": spec["seed"], "model_profile": spec.get("model_profile")}
        for arm in spec["arms"]
    ]
    if method == "build_context":
        return {
            "arms": list(ARMS),
            "benchmark": "static-private-values-v1",
            "target_percent_strictly_above": 90,
            "treatment": "optional three-seller forum",
        }
    if method in ("validate_environment", "prepare_experiment"):
        for p in plans:
            configuration(**p)
        return (
            {"experiment_artifacts": plans}
            if method == "prepare_experiment"
            else {"configs_valid": True}
        )
    if method == "execute_experiment":
        return {"experiment_results": [trial(**p) for p in state["experiment_artifacts"]]}
    raise ValueError("Unknown method")


if __name__ == "__main__":
    if "--quorum" not in sys.argv:
        python = ROOT / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
        sys.exit(subprocess.call([python, __file__, "--quorum"], cwd=ROOT))
    try:
        reply = {"result": dispatch(json.load(sys.stdin))}
    except Exception as exc:
        reply = {"error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps({"api": "researcher/1", **reply}, allow_nan=False))
