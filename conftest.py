from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from quorum.storage import create_backend, load_config
from db.migrate import database_migrations, load_catalog, settings


def pytest_addoption(parser):
    parser.addoption("--remote-config", default=None, help="Disposable PostgreSQL/MinIO YAML configuration")


@pytest.fixture
def remote_backend(request):
    path = request.config.getoption("--remote-config")
    if not path:
        pytest.skip("Pass --remote-config for real PostgreSQL/MinIO tests")
    config = load_config(path)
    schema = "quorum_test_" + uuid4().hex
    config.postgres_minio.postgres.schema_name = schema
    config.postgres_minio.minio.prefix = "tests/" + uuid4().hex + "/"
    migration = settings(Path(path))
    migration["postgres_minio"]["postgres"]["schema"] = schema
    database_migrations(migration, load_catalog(Path("db/migrations")), apply=True)
    backend = create_backend(config)
    backend.open()
    try:
        yield backend
    finally:
        # Exact fixture-owned schema; containers and all remaining objects are disposable.
        from psycopg import sql
        with backend._connect() as conn:
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        backend.close()
