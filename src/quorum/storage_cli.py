"""Application composition root for backend-neutral run commands."""

import argparse
import json
import logging
from contextlib import ExitStack
from pathlib import Path
from typing import Sequence

from quorum.core.config import RunConfig, load_config
from quorum.runner import validate_scenario
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.logging import add_logging_arguments, cli_logging
from quorum.storage import create_backend
from quorum.storage import load_config as load_storage
from quorum.storage.config import default_config_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="quorum store")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "run", "experiment", "replay", "report", "ingest", "materialize", "backfill-analysis"):
        command = sub.add_parser(name)
        add_logging_arguments(command)
        command.add_argument("--storage-config", type=Path, default=default_config_path())
        if name in {"validate", "run", "experiment"}:
            command.add_argument("--config", type=Path, required=True)
            command.add_argument("--seed", type=int)
        if name == "experiment":
            command.add_argument("--seeds", required=True, help="start:end, end exclusive")
        if name in {"replay", "ingest", "materialize", "backfill-analysis"}:
            command.add_argument("--run", required=True, help="Stored run UUID")
        if name == "ingest":
            command.add_argument("--recover", action="store_true", help="Import an interrupted recording as incomplete")
        if name == "report":
            command.add_argument("--experiment", required=True, help="Stored experiment UUID")
    args = parser.parse_args(argv)
    logs = ExitStack()
    try:
        logs.enter_context(cli_logging(args.log_level, args.log_file))
        settings = load_storage(args.storage_config)
        logging.getLogger("quorum.cli").info("Storage: backend=%s; config=%s", settings.backend, args.storage_config.resolve())
        config = None
        if args.command in {"validate", "run", "experiment"}:
            data = load_config(args.config).model_dump()
            if args.seed is not None:
                data["engine"]["seed"] = args.seed
            config = RunConfig.model_validate(data)
            validate_scenario(config)
        if args.command == "validate":
            print(json.dumps({"valid": True, "scenario": config.scenario if config else None}))
            return 0
        with create_backend(settings) as storage:
            if args.command == "run":
                assert config is not None
                result = EngineRuns(storage).execute(config)
            elif args.command == "experiment":
                assert config is not None
                start, end = (int(v) for v in args.seeds.split(":"))
                if start < 0 or end <= start:
                    raise ValueError("Invalid seed range")
                result = EngineExperiments(storage).execute(config, list(range(start, end)))
            elif args.command == "replay":
                result = EngineReplay(storage).replay(args.run)
            elif args.command == "ingest":
                result = storage.ingest_recording(args.run, recover=args.recover)
            elif args.command == "materialize":
                result = storage.materialize_archive(args.run)
            elif args.command == "backfill-analysis":
                from quorum.services.analysis_backfill import backfill
                result = backfill(storage, args.run)
            else:
                result = EngineExperiments(storage).report(args.experiment)
            print(json.dumps(result, sort_keys=True))
            return 0 if result.get("status", "completed") == "completed" else 1
    except Exception as exc:
        logging.getLogger("quorum.cli").exception("Storage command failed: %s: %s", type(exc).__name__, exc)
        return 2
    finally:
        logs.close()
