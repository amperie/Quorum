"""Disposable service harness; configuration is YAML, generated secrets are .env-only."""

import argparse
from pathlib import Path
import secrets
import subprocess
import sys
import time
from uuid import uuid4

import boto3
from botocore.config import Config
import psycopg
import yaml


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args, tests = parser.parse_known_args()
    settings = yaml.safe_load(args.config.read_text())
    docker = settings["docker_command"]
    root = Path("data/test-services") / uuid4().hex
    root.mkdir(parents=True)
    password, object_password = secrets.token_hex(24), secrets.token_hex(24)
    env = root / ".env"
    env.write_text(f"POSTGRES_PASSWORD={password}\nQUORUM_MIGRATION_USER=postgres\nQUORUM_MIGRATION_PASSWORD={password}\n"
                   f"QUORUM_PG_USER=postgres\nQUORUM_PG_PASSWORD={password}\nMINIO_ROOT_USER=quorumtest\n"
                   f"MINIO_ROOT_PASSWORD={object_password}\nQUORUM_MINIO_ACCESS_KEY=quorumtest\nQUORUM_MINIO_SECRET_KEY={object_password}\n")
    raw = yaml.safe_load(Path("config.yaml").read_text())
    storage = raw["storage"]
    storage.update(backend="postgres_minio", secrets_file=".env", maintenance={"orphan_grace_seconds": 0})
    storage["migrations"]["directory"] = "../../../db/migrations"
    storage["postgres_minio"]["postgres"].update(host="127.0.0.1", port=settings["postgres_port"],
        database="quorum_storage_tests", sslmode="disable")
    storage["postgres_minio"]["postgres"].pop("sslrootcert", None)
    storage["postgres_minio"]["minio"] = dict(endpoint=f"http://127.0.0.1:{settings['minio_port']}",
        bucket="quorum-tests", prefix="tests/", versioning="enabled")
    config = root / "config.yaml"
    config.write_text(yaml.safe_dump(raw))
    env_path = env.resolve().as_posix()
    if Path(docker[0]).stem == "wsl":
        env_path = "/mnt/" + env_path[0].lower() + env_path[2:]
    started = []
    keepalive = None
    try:
        if Path(docker[0]).stem == "wsl":
            # WSL may stop its VM after the final foreground process exits,
            # even while systemd-managed Docker services are still running.
            boundary = docker.index("--")
            keepalive = subprocess.Popen([*docker[:boundary + 1], "sh", "-c", "read keepalive"],
                                          stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
        for service, port, image, arguments in [
            ("postgres", f"{settings['postgres_port']}:5432", settings["postgres_image"], []),
            ("minio", f"{settings['minio_port']}:9000", settings["minio_image"], ["server", "/data"]),
        ]:
            name = "quorum-test-" + service + "-" + uuid4().hex[:12]
            subprocess.run([*docker, "run", "-d", "--rm", "--name", name, "--env-file", env_path,
                            "-p", "127.0.0.1:" + port, "--tmpfs", "/var/lib/postgresql/data" if service == "postgres" else "/data",
                            image, *arguments], check=True, timeout=180)
            started.append(name)
        client = boto3.client("s3", endpoint_url=storage["postgres_minio"]["minio"]["endpoint"],
                              aws_access_key_id="quorumtest", aws_secret_access_key=object_password,
                              region_name="us-east-1", config=Config(connect_timeout=2, read_timeout=2, retries={"total_max_attempts": 1}))
        until = time.monotonic() + settings["startup_timeout_seconds"]
        while True:
            try:
                with psycopg.connect(host="127.0.0.1", port=settings["postgres_port"], user="postgres", password=password,
                                     dbname="postgres", connect_timeout=2):
                    pass
                client.list_buckets()
                break
            except Exception:
                if time.monotonic() > until:
                    raise RuntimeError("Disposable test services did not become ready") from None
                time.sleep(1)
        client.create_bucket(Bucket="quorum-tests")
        client.put_bucket_versioning(Bucket="quorum-tests", VersioningConfiguration={"Status": "Enabled"})
        client.close()
        # The reusable DB suite also verifies initial database setup.
        result = subprocess.run([sys.executable, "-m", "tests.postgres_integration", "--config", str(config), "-q"])
        if result.returncode:
            return result.returncode
        return subprocess.run([sys.executable, "-m", "pytest", "--remote-config", str(config), *(tests or ["-q"])]).returncode
    finally:
        try:
            for name in reversed(started):
                try:
                    subprocess.run([*docker, "stop", name], check=False, timeout=60)
                except (OSError, subprocess.TimeoutExpired):
                    print(f"Could not stop fixture container {name}", file=sys.stderr)
        finally:
            if keepalive is not None:
                keepalive.communicate(input=b"done\n", timeout=30)


if __name__ == "__main__":
    sys.exit(main())
