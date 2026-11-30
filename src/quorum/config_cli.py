"""Run any installed scenario or experiment from one configuration file."""
import argparse
import json
import os
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Self

import yaml
from dotenv import dotenv_values
from pydantic import Field, model_validator

from quorum.core.config import NonnegativeInt, RunConfig, StrictConfig, UniqueKeyLoader, load_config
from quorum.core.experiments import ArmSpec
from quorum.core.extensions import load_plugin
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.engine_runs import EngineRuns
from quorum.services.execution import ExecutionConfig
from quorum.services.progress import console_progress, log, stage
from quorum.storage import create_backend
from quorum.storage import load_config as load_storage
from quorum.storage.config import default_config_path


class ExperimentConfig(StrictConfig):
    schema_version: Literal["1"] = "1"
    workflow: Literal["experiment"]
    name: str = ""
    description: str = ""
    base_config: str = Field(min_length=1)
    seeds: list[NonnegativeInt] = Field(min_length=1)
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    arms: list[ArmSpec] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def unique_seeds(self) -> Self:
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("Duplicate experiment seeds")
        if self.arms is not None and len({arm.arm_id for arm in self.arms}) != len(self.arms):
            raise ValueError("Duplicate experiment arms")
        return self


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="q", description=__doc__)
    parser.add_argument("config", type=Path, help="Scenario run, framework experiment, or pack study YAML")
    parser.add_argument("--live", action="store_true", help="Show a live terminal view instead of plain logs")
    args = parser.parse_args(argv)
    try:
        for key, value in dotenv_values(".env", interpolate=False).items():
            if value:
                os.environ.setdefault(key, value)
        data = yaml.load(args.config.read_text(encoding="utf-8-sig"), UniqueKeyLoader)
        if not isinstance(data, dict):
            raise ValueError("Configuration must be a mapping")
        experiment = None
        if "base_config" in data:
            if not isinstance(data["base_config"], str) or not data["base_config"].strip():
                raise ValueError("base_config must name a run configuration")
            config = load_config(args.config.parent / data["base_config"])
            plugin = load_plugin(config.scenario)
            plugin.validate(config)
            if "workflow" not in data:
                return plugin.run_study(args.config, live=args.live)
            experiment = ExperimentConfig.model_validate(data)
        else:
            execution = ExecutionConfig.model_validate(data.pop("execution", {}))
            config = RunConfig.model_validate(data)
            load_plugin(config.scenario).validate(config)
        with console_progress(live_view=args.live):
            storage_path = default_config_path()
            storage_config = load_storage(storage_path)
            log.info("Storage: backend=%s; config=%s", storage_config.backend, storage_path.resolve())
            with create_backend(storage_config) as storage:
                if experiment is None:
                    stage(f"Running {config.scenario}", 1, 1)
                    if execution.backend == "ray":
                        from quorum.services.ray_runs import execute_run
                        result = execute_run(storage, config, execution)
                    else:
                        result = EngineRuns(storage).execute(config)
                else:
                    result = EngineExperiments(storage).execute(config, experiment.seeds, experiment.execution,
                                                               arms=experiment.arms, name=experiment.name,
                                                               description=experiment.description)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 0 if result.get("status") == "completed" else 1
    except Exception as exc:
        print(f"Configured workflow failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        traceback.print_exc()
        return 2
