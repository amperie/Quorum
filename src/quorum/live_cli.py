"""Config-only entry point for a complete live E1 experiment."""
import argparse
import os
from collections.abc import Sequence

from dotenv import dotenv_values

from quorum.experiments.e1.live import main as live_main


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="q", description=__doc__)
    parser.add_argument("config", help="Live E1 study YAML (models, seeds and budget)")
    parser.add_argument("--live", action="store_true", help="Show a live terminal dashboard instead of plain logs")
    args = parser.parse_args(argv)
    for key, value in dotenv_values(".env", interpolate=False).items():
        if value:
            os.environ.setdefault(key, value)
    return live_main(["run", "--config", args.config, "--stage", "pilot", *(["--live"] if args.live else [])])
