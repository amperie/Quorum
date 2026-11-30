"""Build and manage the React UI from a Quorum source checkout."""
import argparse
import shutil
import subprocess
from pathlib import Path
from typing import Sequence


def run(action: str, root: Path | None = None) -> None:
    root = (root or Path(__file__).resolve().parents[3]).resolve()
    frontend = root / "frontend"
    if not (frontend / "package-lock.json").is_file():
        raise ValueError("UI sources not found. Use --root PATH to a Quorum checkout. Installed wheels already contain the compiled UI.")
    npm = shutil.which("npm")
    if not npm:
        raise ValueError("Install Node.js 22.12+ (including npm) to build the UI. Running the compiled UI does not require Node.")
    if action == "install":
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=frontend, check=True)
        action = "build"
    elif not (frontend / "node_modules").is_dir():
        raise ValueError("Frontend dependencies are missing. Run: quorum ui install")
    commands = ["check", "test"] if action == "check" else [action]
    for command in commands:
        subprocess.run([npm, "run", command], cwd=frontend, check=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="quorum ui", description=__doc__, epilog="install: locked npm dependencies + production build; build: compile; check: types + lint + unit tests; dev: Vite with /api proxy to localhost:8765. Python serves production assets directly; no Node server is required.")
    parser.add_argument("action", choices=["install", "build", "check", "dev"])
    parser.add_argument("--root", type=Path, help="Quorum source checkout (defaults to the checkout containing this module)")
    args = parser.parse_args(argv)
    try:
        run(args.action, args.root)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
