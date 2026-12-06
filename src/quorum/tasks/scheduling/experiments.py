"""Scheduling comparisons; the cooperative runtime does not own experimental arms."""
import json
from pathlib import Path
from typing import Any

from quorum.core.config import RunConfig
from quorum.core.experiments import ArmSpec, merge
from quorum.core.extensions import RunExecutor


def arms() -> list[ArmSpec]:
    workers = ("earliest", "critical", "shortest")
    variants = [(f"single_{w}", [w], False) for w in workers]
    variants += [("team", list(workers), False), ("team_critic", list(workers), True)]
    return [ArmSpec(arm_id=name, label=name.replace("_", " ").capitalize(), overrides={
        "actors": [{"actor_id": "coordinator", "policy": "coordinator"},
                   *({"actor_id": w, "policy": "worker"} for w in members),
                   *([{"actor_id": "critic", "policy": "critic"}] if critic else [])],
        "engine": {"information_spaces": None},
        "scenario_params": {"workers": members, "critic": critic}}) for name, members, critic in variants]


def analyze(config: RunConfig, output: Path, execute: RunExecutor) -> Path:
    output.mkdir(parents=True, exist_ok=False)
    rows: list[dict[str, Any]] = []
    for fixture in ("simple", "priorities", "revision", "infeasible"):
        for arm in arms():
            data = merge(config.model_dump(), arm.overrides)
            data["scenario_params"]["task"] = {"fixture": fixture}
            data["run_id"] = f"{fixture}_{arm.arm_id}"
            path = output / fixture / arm.arm_id
            result = execute(RunConfig.model_validate(data), path)
            if result.status != "completed":
                raise RuntimeError(f"experiment failed: {fixture}/{arm.arm_id}")
            report = json.loads((path / "scheduling.json").read_text())
            checked = [c for c in report["candidates"] if c["feasible"] is not None]
            last = checked[-1] if checked else {}
            rows.append({"task": fixture, "arm": arm.arm_id, "outcome": report["outcome"],
                "feasible": last.get("feasible"), "makespan": last.get("makespan"), "hash": result.final_hash})
    target = output / "baselines.json"
    target.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return target
