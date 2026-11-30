from types import SimpleNamespace

import pytest

from quorum.storage.config import StorageConfig
from quorum.storage.errors import Unavailable
from quorum.storage.postgres_minio import PostgresMinioStorageBackend


def test_postgres_connection_preserves_driver_exception(monkeypatch):
    psycopg = pytest.importorskip("psycopg")
    backend = PostgresMinioStorageBackend(StorageConfig(backend="postgres_minio"))
    backend._credentials = {"QUORUM_PG_USER": "test", "QUORUM_PG_PASSWORD": "test"}
    cause = psycopg.OperationalError("connection refused")

    def fail(**kwargs):
        raise cause

    monkeypatch.setattr(psycopg, "connect", fail)
    with pytest.raises(Unavailable, match="connection unavailable") as error:
        backend._connect()
    assert error.value.__cause__ is cause


def test_minio_read_preserves_driver_exception():
    errors = pytest.importorskip("botocore.exceptions")
    backend = PostgresMinioStorageBackend(StorageConfig(backend="postgres_minio"))
    cause = errors.ClientError({"Error": {"Code": "AccessDenied", "Message": "denied"}}, "GetObject")

    def fail(**kwargs):
        raise cause

    backend._client = SimpleNamespace(get_object=fail)
    with pytest.raises(Unavailable, match="Object read unavailable") as error:
        backend._read_blob({"object_key": "test"})
    assert error.value.__cause__ is cause
