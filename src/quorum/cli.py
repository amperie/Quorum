"""Offline-first command-line entry point."""
import argparse
import json
import logging
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Sequence

import yaml

from quorum.core.config import RunConfig, check_output, load_config
from quorum.core.recording import IntegrityError
from quorum.runner import (
    analysis_config,
    experiment_config,
    replay_config,
    report_experiment,
    run_config,
    sensitivity_config,
    validate_scenario,
)
from quorum.services.logging import add_logging_arguments, cli_logging


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(argv) if argv is not None else sys.argv[1:]
    if arguments and Path(arguments[0]).suffix.lower() in {".yaml", ".yml", ".json"}:
        from quorum.config_cli import main as config_main
        return config_main(arguments)
    if arguments and arguments[0] in {"execute", "live"}:
        from quorum.config_cli import main as config_main
        return config_main(arguments[1:])
    if arguments and arguments[0] == "ui":
        from quorum.web.process import main as ui_main
        return ui_main(arguments[1:])
    if arguments and arguments[0] == "serve":
        from quorum.web.server import main as serve_main
        return serve_main(arguments[1:])
    if arguments and arguments[0] == "store":
        from quorum.storage_cli import main as storage_main
        return storage_main(arguments[1:])
    parser = argparse.ArgumentParser(prog="quorum",
        description="Run a configuration with quorum CONFIG.yaml (also q or qm), or use a subcommand.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("execute", help="Run a scenario or study from one config: quorum execute CONFIG")
    sub.add_parser("live", help="Compatibility alias for execute")
    sub.add_parser("store", help="Run, replay and report through the configured storage API")
    sub.add_parser("serve", help="Serve the read-only explorer (requires the web extra)")
    sub.add_parser("ui", help="Start, inspect or stop the UI server using deployment YAML and .env")
    for name in ("validate", "run", "experiment", "sensitivity", "analyze"):
        command = sub.add_parser(name)
        add_logging_arguments(command)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--output", type=Path)
        command.add_argument("--seed", type=int)
        if name == "analyze":
            command.add_argument("--analysis", required=True)
        if name == "experiment":
            command.add_argument("--seeds", required=True, help="start:end, end exclusive")
    replay = sub.add_parser("replay")
    add_logging_arguments(replay)
    replay.add_argument("--run", type=Path, required=True)
    report = sub.add_parser("report")
    add_logging_arguments(report)
    report.add_argument("--experiment", type=Path, required=True)
    args = parser.parse_args(argv)
    logs = ExitStack()
    try:
        logs.enter_context(cli_logging(args.log_level, args.log_file))
        if args.command == "replay":
            result = replay_config(args.run)
            print(json.dumps({"replay_verified": True, "status": result.status,
                              "final_hash": result.final_hash}, sort_keys=True))
            return 0 if result.status == "completed" else 1
        if args.command == "report":
            print(report_experiment(args.experiment))
            return 0
        config = load_config(args.config)
        data = config.model_dump()
        if args.seed is not None:
            data["engine"]["seed"] = args.seed
        if args.output is not None:
            data["engine"]["recording_path"] = str(args.output)
        config = RunConfig.model_validate(data)
        validate_scenario(config)
        output = Path(config.engine.recording_path)
        check_output(output)
        if args.command == "validate":
            print(json.dumps({"valid": True, "scenario": config.scenario}, sort_keys=True))
            return 0
        if args.command == "analyze":
            print(analysis_config(config, args.analysis, output))
            return 0
        if args.command == "sensitivity":
            print(sensitivity_config(config, output))
            return 0
        if args.command == "experiment":
            start, end = (int(v) for v in args.seeds.split(":"))
            if start < 0 or end <= start:
                raise ValueError("seed range must satisfy 0 <= start < end")
            manifest = experiment_config(config, list(range(start, end)), output)
            print(json.dumps({"status": manifest["status"], "runs": len(manifest["runs"])}))
            return 0 if manifest["status"] == "completed" else 1
        result = run_config(config, output)
        print(json.dumps({"status": result.status, "final_hash": result.final_hash,
                          "error": result.error}, sort_keys=True))
        return 0 if result.status == "completed" else 1
    except (ValueError, TypeError, KeyError, OSError, IntegrityError, yaml.YAMLError) as exc:
        logging.getLogger("quorum.cli").exception("error: %s", exc)
        return 2
    finally:
        logs.close()
