import shutil
from contextlib import nullcontext
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from uuid import uuid4

import pytest
import yaml
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from db import deploy, migrate
from quorum.core.config import load_config as load_run
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend, load_config
from quorum.web.app import create_app


def installation(tmp_path, values):
    (tmp_path / "data").mkdir()
    shutil.copy("config.yaml", tmp_path / "config.yaml")
    shutil.copytree("db/migrations", tmp_path / "db/migrations")
    (tmp_path / ".env").write_text("".join(f"{key}='{value}'\n" for key, value in values.items()))
    return tmp_path


def test_credentials_are_stable_and_runtime_file_excludes_admin(tmp_path):
    root = installation(tmp_path, {"QUORUM_PG_ADMIN_USER": "postgres", "QUORUM_PG_ADMIN_PASSWORD": "admin-secret",
                                   "QUORUM_MINIO_ACCESS_KEY": "minio", "QUORUM_MINIO_SECRET_KEY": "minio-secret"})
    first = deploy.credentials(root)
    assert deploy.credentials(root) == first
    assert len(first["QUORUM_PG_PASSWORD"]) >= 32
    raw = deploy.document(root, first)
    assert raw["web"]["host"] == "0.0.0.0"
    assert raw["web"]["allowed_hosts"] == ["*"]
    assert raw["storage"]["secrets_file"] == str(root / "data/runtime.env")
    first["QUORUM_PG_USER"] = first["QUORUM_MIGRATION_USER"]
    (root / ".env").write_text("".join(f"{key}={value}\n" for key, value in first.items()))
    with pytest.raises(ValueError, match="must be different"):
        deploy.credentials(root)


def test_dependency_names_and_service_paths():
    assert deploy.dependencies({}) == ["postgresql.service", "minio.service"]
    with pytest.raises(ValueError):
        deploy.dependencies({"QUORUM_MINIO_SERVICE": "--all.service"})
    unit = deploy.unit_text(PurePosixPath("/srv/quorum checkout"), "researcher", deploy.dependencies({}))
    assert 'User=researcher' in unit and '"/srv/quorum checkout/.venv/bin/python"' in unit
    assert "WorkingDirectory=/srv/quorum checkout\n" in unit
    assert "postgresql.service minio.service" in unit and "Restart=on-failure" in unit
    with pytest.raises(ValueError):
        deploy.unit_text(Path("/srv/%n"), "researcher", [])


@pytest.mark.parametrize("line, expected", [
    ('WorkingDirectory="/srv/quorum"', True),
    ('WorkingDirectory=/srv/quorum', True),
    ('WorkingDirectory=/srv/quorum-other', False),
    ('# WorkingDirectory=/srv/quorum', False),
])
def test_unit_ownership_accepts_legacy_for_repair(line, expected):
    assert deploy.owns_unit(line + "\n", PurePosixPath("/srv/quorum")) is expected


def test_network_host_policy_keeps_authentication(tmp_path):
    token = "t" * 48
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        service = ExplorerService(store)
        app = create_app(service, token, allowed_hosts=["z440", "127.0.0.1"])
        with TestClient(app, base_url="http://z440") as client:
            assert client.get("/api/v1/context").status_code == 401
            assert client.get("/api/v1/context", headers={"Authorization": "Bearer " + token}).status_code == 200
            assert client.get("/", headers={"Host": "other-host"}).status_code == 400
        with TestClient(create_app(service, token, allowed_hosts=["*"]), base_url="http://192.168.1.20") as client:
            assert client.get("/").status_code == 200
            assert client.get("/api/v1/context").status_code == 401


def test_failed_upgrade_stops_ui_without_restarting(tmp_path, monkeypatch):
    root = installation(tmp_path, {"QUORUM_PG_ADMIN_USER": "postgres", "QUORUM_PG_ADMIN_PASSWORD": "admin-secret",
                                   "QUORUM_MINIO_ACCESS_KEY": "minio", "QUORUM_MINIO_SECRET_KEY": "minio-secret"})
    values = deploy.credentials(root)
    deploy.write_private(root / "data/deployment.yaml", yaml.safe_dump(deploy.document(root, values)))
    commands = []
    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(deploy.subprocess, "run", run)
    monkeypatch.setattr(deploy, "pg_connect", lambda *args: nullcontext())
    def fail(*args):
        raise ValueError("migration failure")
    monkeypatch.setattr(deploy, "migrate_database", fail)
    with pytest.raises(ValueError, match="migration failure"):
        deploy.setup(root, values, migrate_only=True)
    assert ["sudo", "systemctl", "start", "postgresql.service", "minio.service"] in commands
    assert ["sudo", "systemctl", "stop", "quorum.service"] in commands
    assert not any("enable" in command or "tee" in command for command in commands)


def test_install_rerun_upgrade_and_replay(request, tmp_path):
    """Fresh database/roles/bucket, least-privileged run, repeat install and new SQL."""
    remote = request.config.getoption("--remote-config")
    if not remote:
        pytest.skip("Requires disposable PostgreSQL/MinIO")
    remote_config = load_config(remote)
    source = dotenv_values(remote_config.secrets_file, interpolate=False)
    pg, obj = remote_config.postgres_minio.postgres, remote_config.postgres_minio.minio
    suffix = uuid4().hex[:12]
    values = {"QUORUM_PG_ADMIN_USER": source[pg.username_env], "QUORUM_PG_ADMIN_PASSWORD": source[pg.password_env],
              "QUORUM_MINIO_ACCESS_KEY": source[obj.access_key_env], "QUORUM_MINIO_SECRET_KEY": source[obj.secret_key_env],
              "QUORUM_PG_HOST": pg.host, "QUORUM_PG_PORT": str(pg.port), "QUORUM_PG_SSLMODE": pg.sslmode,
              "QUORUM_PG_DATABASE": "deploy_" + suffix, "QUORUM_MIGRATION_USER": "owner_" + suffix,
              "QUORUM_PG_USER": "runtime_" + suffix, "QUORUM_MINIO_ENDPOINT": obj.endpoint,
              "QUORUM_MINIO_BUCKET": "deploy-" + suffix}
    root = installation(tmp_path, values)
    values = deploy.credentials(root)
    deploy.setup(root, values, no_service=True)
    config_path = root / "data/deployment.yaml"
    config = load_config(config_path)
    runtime = dotenv_values(config.secrets_file, interpolate=False)
    assert "QUORUM_PG_ADMIN_PASSWORD" not in runtime and "QUORUM_MIGRATION_PASSWORD" not in runtime
    with create_backend(config) as store:
        outcome = EngineRuns(store).execute(load_run(Path("configs/toy.yaml")))
        assert outcome["status"] == "completed"
        assert EngineReplay(store).replay(outcome["run_id"])["final_hash"] == outcome["final_hash"]
        store_id = store.health()["store_id"]
    before = (root / ".env").read_bytes()
    deploy.setup(root, deploy.credentials(root), no_service=True)
    assert (root / ".env").read_bytes() == before
    with create_backend(config) as store:
        assert store.health()["store_id"] == store_id
        assert store.get_run(outcome["run_id"])["status"] == "completed"
        with store._connect() as conn:
            import psycopg
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("DELETE FROM quorum.schema_migrations")
    catalog_path = root / "db/migrations/catalog.yaml"
    catalog = yaml.safe_load(catalog_path.read_text())
    original_count = len(catalog["migrations"])
    catalog["migrations"].append({"id": "0003_setup_probe", "file": "0003_setup_probe.sql"})
    catalog_path.write_text(yaml.safe_dump(catalog))
    new_sql = root / "db/migrations/0003_setup_probe.sql"
    new_sql.write_text("CREATE TABLE setup_probe (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY); "
                       "INSERT INTO setup_probe DEFAULT VALUES;\n")
    deploy.setup(root, values, migrate_only=True, no_service=True)
    deploy.setup(root, values, migrate_only=True, no_service=True)
    with create_backend(config) as store:
        with store._connect() as conn:
            assert conn.execute("SELECT id FROM quorum.setup_probe").fetchall() == [(1,)]
            assert conn.execute("INSERT INTO quorum.setup_probe DEFAULT VALUES RETURNING id").fetchone() == (2,)
        assert EngineReplay(store).replay(outcome["run_id"])["final_hash"] == outcome["final_hash"]
    new_sql.write_text("CREATE TABLE setup_probe (id text);\n")
    with pytest.raises(ValueError, match="[Cc]hecksum|[Cc]hanged"):
        deploy.setup(root, values, migrate_only=True, no_service=True)
    # All remote resources belong to the disposable service harness.
    assert len(migrate.load_catalog(root / "db/migrations")) == original_count + 1
