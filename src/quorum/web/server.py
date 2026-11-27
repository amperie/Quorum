"""Composition root: resolve deployment YAML and inject the selected store."""

import argparse
from pathlib import Path
from typing import Literal, Sequence

import uvicorn
from dotenv import dotenv_values
from pydantic import Field

from db.migrate import read_yaml
from quorum.services.explorer import ExplorerService
from quorum.storage import create_backend, load_config
from quorum.storage.models import Model

from .app import create_app


class WebConfig(Model):
    host: Literal["127.0.0.1", "::1"] = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    token_env: str = "QUORUM_EXPLORER_TOKEN"
    expected_store_id: str | None = None
    max_response_bytes: int = Field(default=8388608, gt=0)
    max_request_bytes: int = Field(default=65536, gt=0)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="quorum serve")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    args = parser.parse_args(argv)
    settings = load_config(args.config)
    web = WebConfig.model_validate(read_yaml(args.config).get("web", {}))
    token = dotenv_values(settings.secrets_file, interpolate=False).get(web.token_env) or ""
    if len(token) < 32:
        raise ValueError("Set the configured explorer token in the secrets file before serving")
    with create_backend(settings) as store:
        service = ExplorerService(store, web.expected_store_id)
        app = create_app(service, token, max_response_bytes=web.max_response_bytes, max_request_bytes=web.max_request_bytes)
        uvicorn.run(app, host=web.host, port=web.port, access_log=False)
    return 0
