"""Local UI lifecycle. Secrets remain in .env; no PID-based process killing."""

import argparse
import http.client
import io
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import portalocker
from dotenv import dotenv_values

from quorum.storage.config import default_config_path

from .server import WebConfig, configuration, deployment, serve


def request(web: WebConfig, token: str, config_id: str, instance: str | None = None) -> dict[str, Any] | None:
    connection = http.client.HTTPConnection("127.0.0.1" if web.host == "0.0.0.0" else web.host,
                                            web.port, timeout=web.control_timeout_seconds)
    try:
        connection.request("POST" if instance else "GET", "/control/v1/server/stop" if instance else "/control/v1/server",
                           body=json.dumps({"instance_id": instance}) if instance else None,
                           headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"UI control returned HTTP {response.status}; check the configured port and token")
        raw = response.read(4097)
        if len(raw) > 4096:
            raise ValueError("Unexpected UI control response")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("config_id") != config_id or not isinstance(data.get("instance_id"), str):
            raise ValueError("The listening server belongs to another configuration")
        return data
    except ConnectionRefusedError:
        return None
    finally:
        connection.close()


def init_token(path: Path) -> dict[str, str]:
    web, settings = deployment(path)
    settings.secrets_file.parent.mkdir(parents=True, exist_ok=True)
    # Lock the append so two initialization commands cannot overwrite credentials.
    with portalocker.Lock(str(settings.secrets_file), mode="a+", timeout=5, encoding="utf-8") as stream:
        stream.seek(0)
        existing = stream.read()
        values = dotenv_values(stream=io.StringIO(existing), interpolate=False)
        if values.get(web.token_env):
            return {"status": "existing", "secrets_file": str(settings.secrets_file), "variable": web.token_env}
        if web.token_env in values:
            # An empty template entry is preserved; dotenv uses the final assignment.
            stream.seek(0, 2)
        stream.write(f"\n{web.token_env}={secrets.token_urlsafe(48)}\n")
        stream.flush()
        os.fsync(stream.fileno())
    return {"status": "created", "secrets_file": str(settings.secrets_file), "variable": web.token_env}


def manage(command: str, path: Path) -> dict[str, Any]:
    path = path.resolve()
    web, token, config_id = configuration(path)
    current = request(web, token, config_id)
    host = "127.0.0.1" if web.host == "0.0.0.0" else f"[{web.host}]" if ":" in web.host else web.host
    url = f"http://{host}:{web.port}"
    if command == "status":
        return {**(current or {"status": "stopped"}), "url": url}
    if command == "stop":
        if not current:
            return {"status": "stopped", "url": url}
        request(web, token, config_id, current["instance_id"])
        deadline = time.monotonic() + web.shutdown_timeout_seconds
        while time.monotonic() < deadline:
            try:
                status = request(web, token, config_id)
            except (ConnectionResetError, ConnectionAbortedError, http.client.RemoteDisconnected):
                # A closing listener may accept then reset. Confirm refusal on a later probe.
                time.sleep(.1)
                continue
            if status is None:
                return {"status": "stopped", "url": url}
            if status["instance_id"] != current["instance_id"]:
                raise ValueError("Server instance changed during shutdown; new instance was not stopped")
            time.sleep(.1)
        raise ValueError("Shutdown is still pending; check status before retrying")
    if current:
        return {**current, "url": url}
    web.log_file.parent.mkdir(parents=True, exist_ok=True)
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    with web.log_file.open("ab") as log:
        child = subprocess.Popen([sys.executable, "-m", "quorum", "serve", "--config", str(path)],
                                 cwd=path.parent, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                 creationflags=flags, start_new_session=os.name != "nt")
    try:
        deadline = time.monotonic() + web.startup_timeout_seconds
        while time.monotonic() < deadline:
            if child.poll() is not None:
                raise ValueError(f"UI server exited; inspect {web.log_file}")
            status = request(web, token, config_id)
            if status:
                return {**status, "url": url, "log_file": str(web.log_file)}
            time.sleep(.1)
        raise ValueError(f"UI startup timed out; inspect {web.log_file}")
    except BaseException:
        if child.poll() is None:
            child.terminate()  # This live child handle cannot refer to a reused PID.
            child.wait(timeout=10)
        raise


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(argv) if argv is not None else sys.argv[1:]
    if arguments and arguments[0] in {"install", "build", "check", "dev"}:
        from quorum.web.build import main as build_main
        return build_main(arguments)
    parser = argparse.ArgumentParser(prog="quorum ui", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("install", "Install locked frontend dependencies and compile the UI"),
                            ("build", "Compile React/TypeScript assets for the Python server"),
                            ("check", "Run frontend types, lint and unit tests"),
                            ("dev", "Run Vite with API proxy to localhost:8765")):
        sub.add_parser(name, help=help_text)
    for name in ("start", "status", "stop", "serve", "init-token"):
        command = sub.add_parser(name)
        command.add_argument("--config", type=Path, default=default_config_path())
    args = parser.parse_args(argv)
    try:
        if args.command == "serve":
            return serve(args.config)
        result = init_token(args.config) if args.command == "init-token" else manage(args.command, args.config)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (ValueError, OSError, http.client.HTTPException, portalocker.exceptions.LockException) as exc:
        # Validation errors can include supplied field values. Never print them.
        print(f"UI command failed ({type(exc).__name__}); check config.yaml, .env and the configured server log.", file=sys.stderr)
        return 2
