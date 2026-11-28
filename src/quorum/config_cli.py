"""Run any installed scenario or experiment from one configuration file."""
import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Self

import yaml
from dotenv import dotenv_values
from pydantic import Field, model_validator

from quorum.core.config import NonnegativeInt, RunConfig, StrictConfig, UniqueKeyLoader, load_config
from quorum.core.extensions import load_plugin
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.engine_runs import EngineRuns
from quorum.services.progress import console_progress, stage
from quorum.storage import create_backend
from quorum.storage import load_config as load_storage
from quorum.storage.config import default_config_path


class ExperimentConfig(StrictConfig):
    schema_version: Literal["1"] = "1"
    workflow: Literal["experiment"]
    base_config: str = Field(min_length=1)
    seeds: list[NonnegativeInt] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_seeds(self) -> Self:
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("Duplicate experiment seeds")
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
            config = RunConfig.model_validate(data)
            load_plugin(config.scenario).validate(config)
        with console_progress(live_view=args.live):
            with create_backend(load_storage(default_config_path())) as storage:
                if experiment is None:
                    stage(f"Running {config.scenario}", 1, 1)
                    result = EngineRuns(storage).execute(config)
                else:
                    result = EngineExperiments(storage).execute(config, experiment.seeds)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 0 if result.get("status") == "completed" else 1
    except Exception as exc:
        print(f"Configured workflow failed: {type(exc).__name__}", file=sys.stderr)
        return 2
