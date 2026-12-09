"""Inspect negotiation configs offline; optionally make one bounded schema call per profile."""
import argparse
import json
import os
import time
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

from quorum.bootstrap import core_registry
from quorum.config_cli import ExperimentConfig
from quorum.core.agent_runtime import AgentStep
from quorum.core.config import ModelBudget, RunConfig, UniqueKeyLoader, load_config
from quorum.core.experiments import merge
from quorum.core.model_errors import diagnostic
from quorum.core.models import AgentModelRequest, ModelGateway, RequestKey
from quorum.packs.market.agents import ExplainedNegotiationDecision, ModelOptions, options
from quorum.packs.market.plugin import validate_scenario


def inspect(path: Path, live: bool = False) -> dict[str, Any]:
    data = yaml.load(path.read_text(encoding="utf-8-sig"), UniqueKeyLoader)
    runs = 1
    if "base_config" in data:
        spec = ExperimentConfig.model_validate(data)
        base = load_config(path.parent / spec.base_config)
        if not spec.arms:
            raise ValueError("negotiation preflight requires explicit arms")
        if len(spec.arms) > 1:
            arms = [{"arm_id": arm.arm_id, **inspect_run(
                RunConfig.model_validate(merge(base.model_dump(), arm.overrides)), len(spec.seeds), live)}
                for arm in spec.arms]
            return {"arms": arms, **{key: sum(arm[key] for arm in arms) for key in (
                "runs", "scheduled_initial_calls", "maximum_logical_calls", "maximum_attempts", "reserved_token_ceiling")},
                "live_schema_check_passed": all(a["live_schema_check_passed"] for a in arms) if live else None}
        cfg = RunConfig.model_validate(merge(base.model_dump(), spec.arms[0].overrides))
        runs = len(spec.seeds)
    else:
        cfg = RunConfig.model_validate(data)
    return inspect_run(cfg, runs, live)


def inspect_run(cfg: RunConfig, runs: int, live: bool) -> dict[str, Any]:
    params = validate_scenario(cfg)
    rounds = (cfg.engine.end_time_us-cfg.engine.start_time_us+cfg.engine.decision_interval_us-1)//cfg.engine.decision_interval_us
    selected = {}
    scheduled_calls = logical_calls = 0
    looping = set()
    for a in cfg.actors:
        p = options(a, {i.symbol for i in params.instruments})
        if isinstance(p, ModelOptions):
            name = p.model_profile if p.model_profile is not None else "[shared model]"
            selected[name] = params.model_profiles[name] if p.model_profile else params.models
            turns = sum(i < rounds for i in set(p.decision_indices)) if p.decision_indices is not None else rounds
            scheduled_calls += turns
            logical_calls += turns * (p.runtime_limits.max_model_calls if p.runtime == "loop" else 1)
            if p.runtime == "loop":
                looping.add(name)
    rows = []
    for name, model in selected.items():
        row: dict[str, Any] = {"profile": name, "provider": model.provider, "model": model.model,
                              "requests_per_minute": model.requests_per_minute}
        if live:
            codec = core_registry().codec
            output = AgentStep if name in looping else ExplainedNegotiationDecision
            codec.register(output)
            response = {"action": "hold", "reasoning": "Schema check."}
            if name in looping:
                response = {"kind": "final", "final_json": json.dumps(response)}
            gateway = ModelGateway(ModelBudget(max_calls=1, max_tokens=model.input_token_limit+model.max_output_tokens,
                timeout_seconds=60, require_usage=True), codec, {"negotiation": output},
                adapter=model.adapter(), allow_live=model.live)
            started = time.perf_counter()
            result = gateway.complete(AgentModelRequest(allow_json_fence=True, allow_trailing_closers=True, key=RequestKey(run_id="preflight", actor_id=name,
                decision_index=0, purpose="schema"), provider=model.provider, model=model.model,
                prompt_version="negotiation-preflight-v3", output_type="negotiation",
                input_token_limit=model.input_token_limit, max_output_tokens=model.max_output_tokens,
                system_prompt="You are checking the framework agent response format. Return only the requested JSON.",
                prompt="Return only this JSON object: " + json.dumps(response)))
            row.update(status=result.status, seconds=round(time.perf_counter()-started, 3),
                       input_tokens=result.input_tokens, output_tokens=result.output_tokens,
                       error_code=diagnostic(result.raw_text).get("code") if result.status != "success" else None)
        rows.append(row)
    return {"runs": runs, "rounds_per_run": rounds, "agents": len(cfg.actors), "profiles": rows,
            "scheduled_initial_calls": runs*scheduled_calls,
            "maximum_logical_calls": runs*logical_calls,
            "maximum_attempts": runs*cfg.engine.model_budget.max_calls if selected else 0,
            "reserved_token_ceiling": runs*cfg.engine.model_budget.max_tokens if selected else 0,
            "live_schema_check_passed": all(r.get("status") == "success" for r in rows) if live else None,
        "note": "Schema checks do not establish negotiation quality, sustained throughput, or available account credit. Ray workers share pacing within one cluster; serial runs share pacing within one process."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--live", action="store_true", help="Make one paid schema check per selected profile")
    args = parser.parse_args()
    for k, v in dotenv_values(".env", interpolate=False).items():
        if v:
            os.environ.setdefault(k, v)
    result = inspect(args.config, args.live)
    print(json.dumps(result, indent=2))
    return int(result["live_schema_check_passed"] is False)


if __name__ == "__main__":
    raise SystemExit(main())
