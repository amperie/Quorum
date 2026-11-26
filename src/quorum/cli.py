"""Offline-first command-line entry point."""
import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

import yaml

from quorum.core.config import check_output, load_config


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="quorum")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "run"):
        command = sub.add_parser(name)
        command.add_argument("--config", type=Path, required=True)
        command.add_argument("--output", type=Path)
        command.add_argument("--seed", type=int)
    replay = sub.add_parser("replay")
    replay.add_argument("--run", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "replay":
            raise ValueError("unsupported-stage: replay is implemented in F6")
        config = load_config(args.config)
        if args.seed is not None:
            data = config.model_dump()
            data["engine"]["seed"] = args.seed
            config = type(config).model_validate(data)
        check_output(args.output or Path(config.engine.recording_path))
        if args.command == "run":
            raise ValueError("unsupported-stage: engine execution is implemented in F3–F8")
        print(json.dumps({"valid": True, "scenario": config.scenario}, sort_keys=True))
        return 0
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
