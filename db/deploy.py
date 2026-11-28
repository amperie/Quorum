"""Repeatable native Linux deployment; existing services, credentials in .env."""

import argparse
import getpass
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

import boto3
import portalocker
import psycopg
import yaml
from botocore.config import Config
from botocore.exceptions import ClientError
from dotenv import dotenv_values, set_key
from psycopg import sql

from db import migrate
from quorum.storage import create_backend, load_config
from quorum.web.process import request
from quorum.web.server import configuration, deployment

ROOT = Path(__file__).resolve().parents[1]
SERVICE = "quorum.service"


def required(values, key):
    value = values.get(key)
    if not value or value == "replace-me":
        raise ValueError(f"Fill {key} in .env")
    return value


def write_private(path, body):
    descriptor, name = tempfile.mkstemp(dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def credentials(root, bootstrap=True):
    path = root / ".env"
    if not path.exists():
        raise ValueError("Copy deploy.env.example to .env and fill existing service credentials")
    os.chmod(path, 0o600)
    values = dict(dotenv_values(path, interpolate=False))
    keys = ["QUORUM_MINIO_ACCESS_KEY", "QUORUM_MINIO_SECRET_KEY"]
    if bootstrap:
        keys += ["QUORUM_PG_ADMIN_USER", "QUORUM_PG_ADMIN_PASSWORD"]
    for key in keys:
        required(values, key)
    for key, default in (("QUORUM_MIGRATION_USER", "quorum_migrator"),
                         ("QUORUM_PG_USER", "quorum_runtime"),
                         ("QUORUM_MIGRATION_PASSWORD", None), ("QUORUM_PG_PASSWORD", None),
                         ("QUORUM_EXPLORER_TOKEN", None)):
        if not values.get(key):
            if not bootstrap:
                raise ValueError(f"Missing existing deployment credential: {key}")
            values[key] = default or secrets.token_urlsafe(48)
            set_key(path, key, values[key])
        required(values, key)
    names = [values.get(key) for key in ("QUORUM_PG_ADMIN_USER", "QUORUM_MIGRATION_USER", "QUORUM_PG_USER")]
    if len(set(names)) != 3:
        raise ValueError("Administrator, migration and runtime roles must be different")
    for name in names[1:]:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name) or name.startswith("pg_"):
            raise ValueError("Use lowercase dedicated PostgreSQL role names")
    return values


def document(root, values):
    raw = migrate.read_yaml(root / "config.yaml")
    raw["web"].update(host="0.0.0.0", port=int(values.get("QUORUM_WEB_PORT") or 8000),
                      allowed_hosts=[h.strip() for h in (values.get("QUORUM_WEB_ALLOWED_HOSTS") or "*").split(",")],
                      log_file=str(root / "data/ui/server.log"))
    storage = raw["storage"]
    storage.update(backend="postgres_minio", secrets_file=str(root / "data/runtime.env"))
    storage["recording"] = {"root": str(root / "data/recordings")}
    storage["migrations"].update(directory=str(root / "db/migrations"),
        maintenance_database=values.get("QUORUM_PG_MAINTENANCE_DATABASE") or "postgres")
    pg = storage["postgres_minio"]["postgres"]
    pg.update(host=values.get("QUORUM_PG_HOST") or "127.0.0.1", port=int(values.get("QUORUM_PG_PORT") or 5432),
              database=values.get("QUORUM_PG_DATABASE") or "quorum", schema=values.get("QUORUM_PG_SCHEMA") or "quorum",
              sslmode=values.get("QUORUM_PG_SSLMODE") or "disable")
    pg.pop("sslrootcert", None)
    if values.get("QUORUM_PG_SSLROOTCERT"):
        pg["sslrootcert"] = str((root / values["QUORUM_PG_SSLROOTCERT"]).resolve())
    obj = storage["postgres_minio"]["minio"]
    for name, default in (("endpoint", "http://127.0.0.1:9000"), ("region", "us-east-1"),
                          ("bucket", "quorum-results"), ("prefix", "v1/"), ("versioning", "enabled")):
        obj[name] = values.get("QUORUM_MINIO_" + name.upper()) or default
    if values.get("QUORUM_MINIO_CA_FILE"):
        obj["ca_file"] = str((root / values["QUORUM_MINIO_CA_FILE"]).resolve())
    return raw


def pg_connect(config, values, user_key, password_key, database):
    pg = config["postgres_minio"]["postgres"]
    return psycopg.connect(host=pg["host"], port=pg["port"], dbname=database,
        user=required(values, user_key), password=required(values, password_key),
        sslmode=pg["sslmode"], sslrootcert=pg.get("sslrootcert", ""), connect_timeout=10, autocommit=True)


def provision_database(config, values):
    pg = config["postgres_minio"]["postgres"]
    owner = values["QUORUM_MIGRATION_USER"]
    with pg_connect(config, values, "QUORUM_PG_ADMIN_USER", "QUORUM_PG_ADMIN_PASSWORD",
                    config["migrations"]["maintenance_database"]) as conn:
        migrate.configure_session(conn, config)
        conn.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", ("quorum:setup:" + pg["database"],))
        for user_key, password_key in (("QUORUM_MIGRATION_USER", "QUORUM_MIGRATION_PASSWORD"),
                                       ("QUORUM_PG_USER", "QUORUM_PG_PASSWORD")):
            name = values[user_key]
            row = conn.execute("SELECT rolsuper, rolcreatedb, rolcreaterole, rolcanlogin, rolreplication, rolbypassrls "
                               "FROM pg_roles WHERE rolname=%s", (name,)).fetchone()
            if row is None:
                conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(name), sql.Literal(values[password_key])))
            elif row != (False, False, False, True, False, False):
                raise ValueError("Existing Quorum role has unexpected privileges; use dedicated roles")
        row = conn.execute("SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=%s",
                           (pg["database"],)).fetchone()
        if row is None:
            conn.execute(sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8' TEMPLATE template0").format(
                sql.Identifier(pg["database"]), sql.Identifier(owner)))
        elif row[0] != owner:
            raise ValueError("Existing database has another owner; choose a dedicated Quorum database")
    # Verify saved passwords; never silently reset an existing role's password.
    for user, password in (("QUORUM_MIGRATION_USER", "QUORUM_MIGRATION_PASSWORD"), ("QUORUM_PG_USER", "QUORUM_PG_PASSWORD")):
        with pg_connect(config, values, user, password, pg["database"]):
            pass


def migrate_database(config, values):
    pg = config["postgres_minio"]["postgres"]
    with migrate.connect(config) as conn:
        row = conn.execute("SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname=%s",
                           (pg["schema"],)).fetchone()
        if row and row[0] != values["QUORUM_MIGRATION_USER"]:
            raise ValueError("Existing schema has another owner")
    migrate.database_migrations(config, migrate.load_catalog(config["migrations"]["directory"]), apply=True)
    with migrate.connect(config) as conn, conn.transaction():
        schema, role = sql.Identifier(pg["schema"]), sql.Identifier(values["QUORUM_PG_USER"])
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(pg["database"]), role))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, role))
        # Explicitly exclude the migration ledger from runtime writes.
        tables = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s AND tablename <> 'schema_migrations'",
                              (pg["schema"],)).fetchall()
        for (table,) in tables:
            conn.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {} TO {}").format(
                sql.Identifier(pg["schema"], table), role))
        sequences = conn.execute("""SELECT s.relname FROM pg_class s
            JOIN pg_namespace n ON n.oid=s.relnamespace
            JOIN pg_depend d ON d.objid=s.oid AND d.classid='pg_class'::regclass
            JOIN pg_class t ON t.oid=d.refobjid AND d.refclassid='pg_class'::regclass
            WHERE s.relkind='S' AND n.nspname=%s AND t.relname <> 'schema_migrations'
              AND d.deptype IN ('a', 'i')""", (pg["schema"],)).fetchall()
        for (sequence,) in sequences:
            conn.execute(sql.SQL("GRANT USAGE, SELECT ON SEQUENCE {} TO {}").format(
                sql.Identifier(pg["schema"], sequence), role))
        conn.execute(sql.SQL("REVOKE ALL ON TABLE {} FROM {}").format(
            sql.Identifier(pg["schema"], "schema_migrations"), role))


def provision_bucket(settings, values):
    obj = settings.postgres_minio.minio
    with closing(boto3.client("s3", endpoint_url=obj.endpoint, region_name=obj.region,
        aws_access_key_id=required(values, obj.access_key_env), aws_secret_access_key=required(values, obj.secret_key_env),
        verify=str(obj.ca_file) if obj.ca_file else True,
        config=Config(connect_timeout=10, read_timeout=30, retries={"total_max_attempts": 3},
                      s3={"addressing_style": "path"}))) as client:
        created = False
        try:
            client.head_bucket(Bucket=obj.bucket)
        except ClientError as exc:
            if str(exc.response["Error"]["Code"]) not in {"404", "NoSuchBucket", "NotFound"}:
                raise
            args = {"Bucket": obj.bucket}
            if obj.region != "us-east-1":
                args["CreateBucketConfiguration"] = {"LocationConstraint": obj.region}
            client.create_bucket(**args)
            created = True
        if created and obj.versioning == "enabled":
            client.put_bucket_versioning(Bucket=obj.bucket, VersioningConfiguration={"Status": "Enabled"})
        actual = client.get_bucket_versioning(Bucket=obj.bucket).get("Status") == "Enabled"
        if actual != (obj.versioning == "enabled"):
            raise ValueError("Existing bucket versioning differs from .env; no bucket settings were changed")
        try:
            client.get_bucket_policy(Bucket=obj.bucket)
        except ClientError as exc:
            if exc.response["Error"]["Code"] not in {"NoSuchBucketPolicy", "NoSuchPolicy"}:
                raise
        else:
            raise ValueError("Use a private dedicated bucket without an anonymous-access policy")


def systemctl(*args, check=True):
    return subprocess.run(["sudo", "systemctl", *args], check=check)


def dependencies(values):
    units = [values.get("QUORUM_POSTGRES_SERVICE") or "postgresql.service",
             values.get("QUORUM_MINIO_SERVICE") or "minio.service"]
    if any(not re.fullmatch(r"[A-Za-z0-9_.@-]+\.service", unit) or unit.startswith("-") for unit in units):
        raise ValueError("Invalid dependency systemd service name")
    return units


def unit_text(root, user, units):
    if any(c in str(root) for c in '\n\r%$"\\') or any(c.isspace() for c in user):
        raise ValueError("Unsupported service path or user")
    return f'''[Unit]
Description=Quorum Explorer
After=network-online.target {' '.join(units)}
Wants=network-online.target {' '.join(units)}

[Service]
Type=simple
User={user}
WorkingDirectory={root}
ExecStart="{root}/.venv/bin/python" -m quorum ui serve --config "{root}/data/deployment.yaml"
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
'''


def wait_ui(path):
    web, token, config_id = configuration(path)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if request(web, token, config_id):
            print(f"Quorum ready on port {web.port}; use http://<server-address>:{web.port}")
            return
        time.sleep(.5)
    raise RuntimeError("UI did not become ready; run sudo journalctl -u quorum.service")


def owns_unit(body, root):
    # Accept the original quoted form so setup can repair already-installed units.
    return bool({f'WorkingDirectory="{root}"', f"WorkingDirectory={root}"}.intersection(body.splitlines()))


def setup(root, values, migrate_only=False, no_service=False):
    path = root / "data/deployment.yaml"
    if not no_service:
        installed = Path("/etc/systemd/system") / SERVICE
        if installed.exists() and not owns_unit(installed.read_text(), root):
            raise ValueError("Existing quorum.service belongs to another installation; leave it unchanged")
        systemctl("start", *dependencies(values))
        if subprocess.run(["systemctl", "is-active", "--quiet", SERVICE]).returncode == 0:
            systemctl("stop", SERVICE)
    if not migrate_only:
        write_private(path, yaml.safe_dump(document(root, values), sort_keys=False))
        runtime = {k: values[k] for k in ("QUORUM_PG_USER", "QUORUM_PG_PASSWORD", "QUORUM_MINIO_ACCESS_KEY",
                                          "QUORUM_MINIO_SECRET_KEY", "QUORUM_EXPLORER_TOKEN")}
        # dotenv quoting must preserve literal $, #, quotes and backslashes.
        write_private(root / "data/runtime.env", "")
        for key, value in runtime.items():
            set_key(root / "data/runtime.env", key, value)
    deployment(path)  # Validate before any database or object-store mutation.
    config = migrate.settings(path)
    config["secrets_file"] = root / ".env"
    migrate.load_catalog(config["migrations"]["directory"])
    if not no_service:
        deadline = time.monotonic() + 30
        while True:
            try:
                user, password = (("QUORUM_MIGRATION_USER", "QUORUM_MIGRATION_PASSWORD") if migrate_only
                                  else ("QUORUM_PG_ADMIN_USER", "QUORUM_PG_ADMIN_PASSWORD"))
                with pg_connect(config, values, user, password, config["migrations"]["maintenance_database"]):
                    break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(1)
    if not migrate_only:
        provision_database(config, values)
    migrate_database(config, values)
    settings = load_config(path)
    if not migrate_only:
        provision_bucket(settings, values)
    with create_backend(settings):
        print("PostgreSQL and MinIO health checks passed")
    if not no_service:
        unit = unit_text(root, getpass.getuser(), dependencies(values))
        candidate = root / "data/quorum.service"
        write_private(candidate, unit)
        subprocess.run(["systemd-analyze", "verify", str(candidate)], check=True)
        subprocess.run(["sudo", "tee", "/etc/systemd/system/" + SERVICE], input=unit, text=True,
                       stdout=subprocess.DEVNULL, check=True)
        systemctl("daemon-reload")
        systemctl("enable", "--now", SERVICE)
        wait_ui(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "start", "stop", "status"])
    parser.add_argument("--migrate-only", action="store_true", help="Apply pending migrations to the existing deployment")
    parser.add_argument("--no-service", action="store_true", help="Provision/migrate only; do not manage systemd")
    args = parser.parse_args(argv)
    if args.action != "setup" and (args.migrate_only or args.no_service):
        parser.error("Setup options require setup")
    if not args.no_service and (sys.platform != "linux" or os.getuid() == 0):
        parser.error("Run as an ordinary Linux account; the script invokes sudo for service management")
    root = ROOT
    (root / "data").mkdir(exist_ok=True)
    try:
        with portalocker.Lock(str(root / "data/setup.lock"), timeout=5):
            if args.action == "setup":
                setup(root, credentials(root, not args.migrate_only), args.migrate_only, args.no_service)
            elif args.action == "stop":
                systemctl("stop", SERVICE)
            else:
                values = dict(dotenv_values(root / ".env", interpolate=False))
                units = dependencies(values)
                if args.action == "status":
                    return systemctl("status", "--no-pager", *units, SERVICE, check=False).returncode
                systemctl("start", *units)
                systemctl("start", SERVICE)
                wait_ui(root / "data/deployment.yaml")
        return 0
    except Exception as exc:
        # Driver exceptions can include credentials and SQL. Never print them.
        print(f"Setup failed ({type(exc).__name__}); check .env, docs/linux-setup.md and service logs. "
              "The UI is not restarted after a migration failure.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
