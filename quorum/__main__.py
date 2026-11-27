import argparse

import yaml

from core.contracts import EngineConfig


def main():
    parser = argparse.ArgumentParser(description="Quorum deterministic simulation")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "run"):
        child = sub.add_parser(command)
        child.add_argument("--config", required=True)
    sub.add_parser("replay").add_argument("--run", required=True)
    args = parser.parse_args()
    if args.command != "validate":
        parser.exit(2, "Execution integration is not available at this stage\n")
    with open(args.config, encoding="utf-8") as stream:
        config = EngineConfig.model_validate(yaml.safe_load(stream))
    print(f"Validated engine schema {config.schema_version}")


if __name__ == "__main__":
    main()
