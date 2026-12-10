"""Run any installed scenario or experiment from one configuration file."""
import argparse
import json
import logging
import os
import sys
from collections.abc import Sequence
from contextlib import ExitStack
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
from quorum.services.logging import add_logging_arguments, cli_logging
from quorum.services.progress import console_progress, stage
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
    parser = argparse.ArgumentParser(prog="q", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog="""
Workflows:
  Aliases: q CONFIG, qm CONFIG, and quorum CONFIG.yaml use this runner.
  Run YAML: execute one simulation using its scenario, engine and actors.
  Experiment YAML (workflow: experiment): execute each seed/arm combination.
    base_config resolves relative to the experiment YAML file.
  Custom study YAML: delegate to the scenario pack; --ray-workers is unsupported.

Execution:
  Without --ray-workers, use YAML execution settings (serial by default).
  --ray-workers N selects local Ray and overrides backend, mode, address and
  max_parallel_runs. Other YAML execution settings remain in effect.
  Workers run whole simulations, not individual agents. A single-run YAML still
  runs only once. Choose N to fit available CPU and memory; the default is one
  logical CPU per worker. Remote Ray settings remain available through YAML.
  --live changes terminal presentation only, not model-provider permissions.

Storage:
  Uses data/deployment.yaml when present, otherwise config.yaml, relative to
  the working directory. Reads .env without replacing existing environment values.

Examples:
  q configs/toy.yaml
  q configs/toy_experiment.yaml --live
  q configs/market/market_scale_10x100_experiment.yaml --ray-workers 10
  uv run --locked --no-dev q configs/toy_experiment.yaml --ray-workers 2

Exit status: 0 completed/help, 1 failed workflow, 2 invalid arguments/configuration.
Running q without arguments prints this help and exits.
""")
    parser.add_argument("config", type=Path, help="Scenario run, framework experiment, or pack study YAML")
    parser.add_argument("--live", action="store_true", help="Show a live terminal view instead of plain logs")
    parser.add_argument("--ray-workers", type=int, metavar="N",
                        help="Run with local Ray, at most N concurrent runs (1-256); overrides YAML")
    add_logging_arguments(parser)
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    if args.ray_workers is not None and not 1 <= args.ray_workers <= 256:
        parser.error("--ray-workers must be between 1 and 256")
    logs = ExitStack()
    try:
        logs.enter_context(cli_logging(args.log_level, args.log_file))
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
                if args.ray_workers is not None:
                    parser.error("--ray-workers is not supported for pack-owned custom studies")
                return plugin.run_study(args.config, live=args.live)
            experiment = ExperimentConfig.model_validate(data)
            execution = experiment.execution
        else:
            execution = ExecutionConfig.model_validate(data.pop("execution", {}))
            config = RunConfig.model_validate(data)
            load_plugin(config.scenario).validate(config)
        if args.ray_workers is not None:
            execution = ExecutionConfig.model_validate({**execution.model_dump(),
                "backend": "ray", "mode": "local", "address": None,
                "max_parallel_runs": args.ray_workers})
        with console_progress(live_view=args.live):
            storage_path = default_config_path()
            settings = load_storage(storage_path)
            if execution.publication is not None:
                settings.recording.publication = execution.publication
            logging.getLogger("quorum.cli").info("Storage: backend=%s; config=%s", settings.backend, storage_path.resolve())
            with create_backend(settings) as storage:
                if experiment is None:
                    stage(f"Running {config.scenario}", 1, 1)
                    if execution.backend == "ray":
                        from quorum.services.ray_runs import execute_run
                        result = execute_run(storage, config, execution)
                    else:
                        result = EngineRuns(storage).execute(config)
                else:
                    result = EngineExperiments(storage).execute(config, experiment.seeds, execution,
                                                               arms=experiment.arms, name=experiment.name,
                                                               description=experiment.description)
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 0 if result.get("status") == "completed" else 1
    except Exception as exc:
        logging.getLogger("quorum.cli").exception("Configured workflow failed: %s: %s", type(exc).__name__, exc)
        return 2
    finally:
        logs.close()
