#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! command -v uv >/dev/null 2>&1; then
  python3 -m venv data/setup-tools
  data/setup-tools/bin/python -m pip install uv
  export PATH="$PWD/data/setup-tools/bin:$PATH"
fi
uv sync --locked --python 3.12 --no-dev --extra postgres --extra web --extra bedrock
.venv/bin/python -m quorum ui install
.venv/bin/python -m db.deploy setup "$@"
.venv/bin/python -m quorum.install_cli
