"""Composition root: resolve deployment YAML and inject the selected store."""

import argparse
import secrets
from hashlib import sha256
from pathlib import Path
from typing import Literal, Sequence
from uuid import uuid4

import uvicorn
from dotenv import dotenv_values
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field

from db.migrate import read_yaml
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend, load_config
from quorum.storage.config import default_config_path
from quorum.storage.models import Model

from .app import create_app


class WebConfig(Model):
    host: Literal["127.0.0.1", "::1", "0.0.0.0"] = "127.0.0.1"
    allowed_hosts: list[str] = Field(default_factory=lambda: ["localhost", "127.0.0.1", "[::1]"])
    port: int = Field(default=8000, ge=1, le=65535)
    token_env: str = Field(default="QUORUM_EXPLORER_TOKEN", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    expected_store_id: str | None = None
    max_response_bytes: int = Field(default=8388608, gt=0)
    max_request_bytes: int = Field(default=65536, gt=0)
    log_file: Path = Path("data/ui/server.log")
    startup_timeout_seconds: int = Field(default=30, ge=1, le=300)
    shutdown_timeout_seconds: int = Field(default=15, ge=1, le=300)
    control_timeout_seconds: int = Field(default=5, ge=1, le=60)


class StopRequest(Model):
    instance_id: str


def deployment(path: Path) -> tuple[WebConfig, StorageConfig]:
    path = path.resolve()
    settings = load_config(path)
    web = WebConfig.model_validate(read_yaml(path).get("web", {}))
    web.log_file = path.parent / web.log_file
    if web.log_file.resolve() in {path, settings.secrets_file.resolve()}:
        raise ValueError("The server log must differ from configuration and secrets files")
    return web, settings


def configuration(path: Path) -> tuple[WebConfig, str, str]:
    path = path.resolve()
    web, settings = deployment(path)
    token = dotenv_values(settings.secrets_file, interpolate=False).get(web.token_env) or ""
    if len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError("Set a token of at least 32 ASCII characters without whitespace in the configured secrets file")
    return web, token, sha256(str(path).encode()).hexdigest()


def serve(path: Path) -> int:
    web, token, config_id = configuration(path)
    with create_backend(load_config(path)) as store:
        service = ExplorerService(store, web.expected_store_id)
        app = create_app(service, token, max_response_bytes=web.max_response_bytes,
                         max_request_bytes=web.max_request_bytes,
                         allowed_hosts=["localhost", "127.0.0.1", "[::1]", *web.allowed_hosts])
        server = uvicorn.Server(uvicorn.Config(app, host=web.host, port=web.port, access_log=False))
        identity = {"instance_id": str(uuid4()), "config_id": config_id, "status": "running"}
        bearer = HTTPBearer(auto_error=False)

        def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
            if credentials is None or not secrets.compare_digest(credentials.credentials.encode(), token.encode()):
                raise HTTPException(401, "Authentication required")

        @app.get("/control/v1/server", dependencies=[Depends(authenticate)])
        def status() -> dict[str, str]:
            return {**identity, "status": "stopping" if server.should_exit else "running"}

        @app.post("/control/v1/server/stop", dependencies=[Depends(authenticate)])
        def stop(request: StopRequest) -> dict[str, str]:
            if request.instance_id != identity["instance_id"]:
                raise HTTPException(409, "Server instance changed; refresh status")
            server.should_exit = True
            return {**identity, "status": "stopping"}

        server.run()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="quorum serve")
    parser.add_argument("--config", type=Path, default=default_config_path())
    args = parser.parse_args(argv)
    return serve(args.config)
