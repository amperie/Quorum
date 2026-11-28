"""Register a user-level q launcher for a native Linux checkout."""
import shlex
from pathlib import Path


def install(root: Path, home: Path) -> Path:
    root = root.resolve()
    if "\n" in str(root) or "\r" in str(root):
        raise ValueError("Checkout path must not contain line breaks")
    if not (root / ".venv/bin/python").is_file():
        raise ValueError("Run installation from the configured Linux checkout")
    target = home / ".local/bin/q"
    marker = f"# Quorum launcher: {root}"
    if target.is_symlink() or (target.exists() and marker not in target.read_text().splitlines()):
        raise ValueError(f"Existing {target} belongs to another command or checkout")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f"#!/bin/sh\n{marker}\nset -eu\ncd {shlex.quote(str(root))}\n"
                      'exec .venv/bin/python -m quorum execute "$@"\n')
    target.chmod(0o755)
    return target


def main() -> None:
    print(f"Registered {install(Path.cwd(), Path.home())}")
    print('If q is not found, run: export PATH="$HOME/.local/bin:$PATH"')


if __name__ == "__main__":
    main()
