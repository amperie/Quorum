"""Serial paired-arm orchestration with fresh inputs and complete status accounting."""
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Any, Self

from pydantic import Field, model_validator

from quorum.core.config import Identifier, NonnegativeInt, StrictConfig
from quorum.core.contracts import RunResult
from quorum.core.recording import durable_json


class ArmSpec(StrictConfig):
    arm_id: Identifier
    label: str = ""
    description: str = ""
    overrides: dict[str, Any] = Field(default_factory=dict)


class ExperimentSpec(StrictConfig):
    description: str = ""
    base_config: dict[str, Any]
    arms: list[ArmSpec]
    seeds: list[NonnegativeInt]

    @model_validator(mode="after")
    def unique(self) -> Self:
        if not self.arms or not self.seeds:
            raise ValueError("experiment needs arms and seeds")
        if len({a.arm_id for a in self.arms}) != len(self.arms) or len(set(self.seeds)) != len(self.seeds):
            raise ValueError("duplicate arms or seeds")
        if not isinstance(self.base_config.get("engine"), dict):
            raise ValueError("base config requires engine settings")
        return self


def merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in overrides.items():
        if key not in result:
            raise ValueError(f"unknown override field: {key}")
        if isinstance(value, dict) and isinstance(result[key], dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def run_experiment(spec: ExperimentSpec, output: Path,
                   run_one: Callable[[dict[str, Any], str, str, Path], RunResult]) -> dict[str, Any]:
    spec = ExperimentSpec.model_validate(spec.model_dump())
    for arm_spec in spec.arms:
        if isinstance(arm_spec.overrides.get("engine"), dict) and "seed" in arm_spec.overrides["engine"]:
            raise ValueError("arm overrides cannot replace the paired episode seed")
    # Preflight all overrides before creating output; individual run schemas are checked by run_one.
    configs = {arm.arm_id: merge(spec.base_config, arm.overrides) for arm in spec.arms}
    output.mkdir(parents=True, exist_ok=False)
    entries = [{"seed": seed, "arm": arm.arm_id, "status": "pending"}
               for seed in spec.seeds for arm in spec.arms]
    manifest: dict[str, Any] = {"schema_version": 1, "status": "running", "runs": entries,
                                "scenario": spec.base_config.get("scenario")}
    durable_json(output / "experiment.json", manifest)
    for entry in entries:
        seed, arm = entry["seed"], entry["arm"]
        entry["status"] = "running"
        durable_json(output / "experiment.json", manifest, replace=True)
        try:
            config = deepcopy(configs[str(arm)])
            config["engine"]["seed"] = seed
            result = run_one(config, f"seed:{seed}", f"seed{seed}-{arm}",
                             output / f"seed{seed}" / str(arm))
            if result.status not in {"completed", "failed"}:
                raise ValueError("run returned an invalid completion status")
            entry.update(status=result.status, result_hash=result.final_hash, error=result.error)
        except Exception as exc:
            entry.update(status="failed", error=f"{type(exc).__name__}: {exc}")
        durable_json(output / "experiment.json", manifest, replace=True)
    manifest["status"] = "completed" if all(e["status"] == "completed" for e in entries) else "failed"
    durable_json(output / "experiment.json", manifest, replace=True)
    return manifest
