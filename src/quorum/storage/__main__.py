"""Backend-neutral administrative CLI."""

import argparse
import json

from quorum.storage.config import default_config_path

from . import create_backend, load_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=default_config_path())
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("health", "maintain", "migrate"):
        sub.add_parser(command)
    sub.add_parser("export").add_argument("path")
    importing = sub.add_parser("import")
    importing.add_argument("path")
    importing.add_argument("--key", required=True)
    args = parser.parse_args()
    try:
        with create_backend(load_config(args.config)) as backend:
            if args.command == "health":
                result = backend.health()
            elif args.command == "maintain":
                result = backend.reconcile()
            elif args.command == "migrate":
                result = backend.migrate_schema()
            elif args.command == "export":
                result = backend.export_bundle(args.path)
            else:
                result = backend.import_bundle(args.path, key=args.key).model_dump()
            print(json.dumps(result, sort_keys=True))
    except Exception as exc:
        # Validation and SDK errors can include user input or connection strings.
        print(f"Storage operation failed: {type(exc).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
