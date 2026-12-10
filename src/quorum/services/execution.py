"""Deployment-only execution settings; never part of scientific configuration."""

from typing import Any, Literal, Self

from pydantic import Field, model_validator

from quorum.core.analysis import PublicationPolicy
from quorum.core.config import StrictConfig


class ExecutionConfig(StrictConfig):
    publication: PublicationPolicy | None = None
    backend: Literal["serial", "ray"] = "serial"
    mode: Literal["local", "remote"] = "local"
    address: str | None = None
    max_parallel_runs: int = Field(default=2, ge=1, le=256)
    max_parallel_imports: int = Field(default=3, ge=1, le=32)
    cpus_per_run: int = Field(default=1, ge=1)
    runtime_env: dict[str, Any] = Field(default_factory=dict)
    namespace: str = "quorum"
    max_result_bytes: int = Field(default=268435456, ge=1)
    task_timeout_seconds: int = Field(default=3600, ge=1)
    shutdown_grace_seconds: int = Field(default=1800, ge=0)

    @model_validator(mode="after")
    def connection(self) -> Self:
        if self.mode == "remote" and not (self.address and self.address.strip()):
            raise ValueError("Remote Ray execution requires an address")
        if self.mode == "local" and self.address is not None:
            raise ValueError("Local Ray execution cannot specify a remote address")
        if self.address and self.address.startswith(("http://", "https://")):
            raise ValueError("Use a Ray Client endpoint (ray://), not an HTTP Jobs API URL")
        return self
