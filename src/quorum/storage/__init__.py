from .base import StorageBackend
from .config import StorageConfig, load_config


def create_backend(config, access=None):
    if config.backend == "file":
        from .file import FileStorageBackend
        return FileStorageBackend(config, access)
    from .postgres_minio import PostgresMinioStorageBackend
    return PostgresMinioStorageBackend(config, access)


__all__ = ["StorageBackend", "StorageConfig", "create_backend", "load_config"]
