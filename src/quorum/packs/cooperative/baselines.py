"""Matched task/round budgets; single-worker controls retain the same coordinator."""
import json
from pathlib import Path
from typing import Any

from quorum.core.config import RunConfig
from quorum.core.experiments import ArmSpec, merge
from quorum.core.extensions import RunExecutor
from quorum.packs.cooperative.protocol import STRATEGIES


def arms(config: RunConfig) -> list[ArmSpec]:
    variants = [(f"single_{worker}", [worker], False) for worker in STRATEGIES]
    variants += [("team", list(STRATEGIES), False), ("team_critic", list(STRATEGIES), True)]
    result = []
    for name, workers, critic in variants:
        actors = [{"actor_id": "coordinator", "policy": "coordinator"}]
        actors += [{"actor_id": worker, "policy": "worker"} for worker in workers]
        if critic:
            actors.append({"actor_id": "critic", "policy": "critic"})
        result.append(ArmSpec(arm_id=name, label=name.replace("_", " ").capitalize(),
            overrides={"actors": actors, "engine": {"information_spaces": None},
                       "scenario_params": {"workers": workers, "critic": critic}}))
    return result


def analyze(config: RunConfig, output: Path, execute: RunExecutor) -> Path:
    variants = arms(config)
    output.mkdir(parents=True, exist_ok=False)
    rows: list[dict[str, Any]] = []
    for name in ("simple", "priorities", "revision", "infeasible"):
        for arm in variants:
            data = merge(config.model_dump(), arm.overrides)
            data["scenario_params"]["fixture"] = name
            data["run_id"] = f"{name}_{arm.arm_id}"
            path = output / name / arm.arm_id
            result = execute(RunConfig.model_validate(data), path)
            if result.status != "completed":
                raise RuntimeError(f"baseline failed: {name}/{arm.arm_id}: {result.error}")
            state = json.loads((path / "cooperative.json").read_text(encoding="utf-8"))
            last = state["evaluations"][-1] if state["evaluations"] else None
            rows.append({"task": name, "arm": arm.arm_id, "outcome": state["outcome"],
                "feasible": not last["result"]["violations"] if last else False,
                "makespan": last["result"]["makespan"] if last else None,
                "actions": state["actions"], "evaluations": len(state["evaluations"]),
                "revisions": max(0, state["round"] - 1), "hash": result.final_hash})
    (output / "baselines.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    lines = ["# Deterministic cooperative baselines", "",
        "All variants use the same task, seed, round/action ceilings and simulation horizon.",
        "Single-worker controls retain coordinator/evaluator overhead. These are deterministic",
        "fixtures, not evidence about LLM collaboration; repeated seeds are not independent samples.",
        "Makespan is meaningful for quality comparison only when feasible. No model calls or external research.", "",
        "| Task | Arm | Outcome | Feasible | Makespan | Actions | Evaluations | Revisions |",
        "|---|---|---|---|---:|---:|---:|---:|"]
    for row in rows:
        lines.append("| " + " | ".join(str(row[key]) for key in (
            "task", "arm", "outcome", "feasible", "makespan", "actions", "evaluations", "revisions")) + " |")
    target = output / "baselines.md"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target
