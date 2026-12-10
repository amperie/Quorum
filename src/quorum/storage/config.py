from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, model_validator

from db.migrate import read_yaml
from quorum.core.analysis import PublicationPolicy

from .models import Model


class FileConfig(Model):
    root: Path = Path("data/quorum")
    lock_timeout_seconds: int = Field(default=30, gt=0)
    max_scan_records: int = Field(default=1000000, gt=0)


class RecordingConfig(Model):
    # Remote-backed execution spools locally before publishing into PostgreSQL/MinIO.
    root: Path = Path("data/recordings")
    publication: PublicationPolicy = Field(default_factory=PublicationPolicy)


class PostgresConfig(Model):
    host: str = "localhost"
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(default="quorum", pattern=r"^[a-z][a-z0-9_]{0,62}$")
    schema_name: str = Field(default="quorum", alias="schema", pattern=r"^[a-z][a-z0-9_]{0,62}$")
    sslmode: Literal["disable", "require", "verify-ca", "verify-full"] = "verify-full"
    sslrootcert: Path | None = None
    connect_timeout_seconds: int = Field(default=10, gt=0)
    statement_timeout_seconds: int = Field(default=30, gt=0)
    pool_max_size: int = Field(default=8, ge=2, le=128)
    pool_timeout_seconds: int = Field(default=30, gt=0)
    username_env: str = "QUORUM_PG_USER"
    password_env: str = "QUORUM_PG_PASSWORD"

    @model_validator(mode="after")
    def dedicated_schema(self):
        if self.schema_name in {"public", "information_schema"} or self.schema_name.startswith("pg_"):
            raise ValueError("Use a dedicated storage schema")
        return self


class MinioConfig(Model):
    endpoint: str = "https://localhost:9000"
    region: str = "us-east-1"
    bucket: str = "quorum-results"
    prefix: str = "v1/"
    access_key_env: str = "QUORUM_MINIO_ACCESS_KEY"
    secret_key_env: str = "QUORUM_MINIO_SECRET_KEY"
    ca_file: Path | None = None
    versioning: Literal["disabled", "enabled"] = "disabled"
    request_timeout_seconds: int = Field(default=30, gt=0)

    @model_validator(mode="after")
    def endpoint_safe(self):
        url = urlsplit(self.endpoint)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Invalid object endpoint or embedded credentials")
        if not self.prefix.endswith("/") or ".." in self.prefix or self.prefix.startswith("/"):
            raise ValueError("Use a relative managed prefix ending in slash")
        return self


class RemoteConfig(Model):
    postgres: PostgresConfig = Field(default_factory=PostgresConfig)
    minio: MinioConfig = Field(default_factory=MinioConfig)


class QueryConfig(Model):
    projection_cache_bytes: int = Field(default=16 * 1024 * 1024, gt=0)
    max_scan_records: int = Field(default=1000000, gt=0)
    max_selected_runs: int = Field(default=20, ge=1, le=20)
    max_graph_nodes: int = Field(default=1000, gt=0)
    max_artifact_bytes: int = Field(default=8388608, gt=0)
    max_series_source_bytes: int = Field(default=67108864, gt=0)
    max_points: int = Field(default=1000, gt=0)
    max_page_size: int = Field(default=1000, gt=0)
    max_event_range: int = Field(default=10000, gt=0)


class ArtifactConfig(Model):
    import_workers: int = Field(default=4, ge=1, le=16)
    max_upload_bytes: int = Field(default=1073741824, gt=0)
    max_bundle_bytes: int = Field(default=2147483648, gt=0)
    chunk_enabled: bool = True
    chunk_target_bytes: int = Field(default=8388608, ge=1024, le=67108864)
    chunk_member_bytes: int = Field(default=1048576, ge=1, le=67108864)
    chunk_max_artifacts: int = Field(default=512, ge=1, le=8192)


class MaintenanceConfig(Model):
    orphan_grace_seconds: int = Field(default=86400, ge=0)
    retry_initial_seconds: int = Field(default=1, gt=0)
    retry_max_seconds: int = Field(default=300, gt=0)


def default_metadata_namespaces() -> dict[str, dict[str, Literal["str", "int", "float", "bool"]]]:
    return {"user": {"notes": "str", "external_id": "str"}}


class StorageConfig(Model):
    backend: Literal["file", "postgres_minio"] = "file"
    schema_version: Literal[1] = 1
    secrets_file: Path = Path(".env")
    file: FileConfig = Field(default_factory=FileConfig)
    recording: RecordingConfig = Field(default_factory=RecordingConfig)
    postgres_minio: RemoteConfig = Field(default_factory=RemoteConfig)
    query: QueryConfig = Field(default_factory=QueryConfig)
    artifacts: ArtifactConfig = Field(default_factory=ArtifactConfig)
    maintenance: MaintenanceConfig = Field(default_factory=MaintenanceConfig)
    metadata_namespaces: dict[str, dict[str, Literal["str", "int", "float", "bool"]]] = Field(
        default_factory=default_metadata_namespaces)
    metadata_max_bytes: int = Field(default=65536, gt=0)


def default_config_path() -> Path:
    deployed = Path("data/deployment.yaml")
    return deployed if deployed.exists() else Path("config.yaml")


def load_config(path):
    path = Path(path).resolve()
    raw = dict(read_yaml(path)["storage"])
    raw.pop("migrations", None)  # Validated separately by the administration CLI.
    config = StorageConfig.model_validate(raw)
    for obj, field in [(config, "secrets_file"), (config.file, "root"),
                       (config.recording, "root"),
                       (config.postgres_minio.postgres, "sslrootcert"), (config.postgres_minio.minio, "ca_file")]:
        value = getattr(obj, field)
        if value is not None:
            setattr(obj, field, path.parent / value)
    return config
