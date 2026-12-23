"""Bounded explorer requests, independent of physical persistence."""

from typing import Literal

from pydantic import Field, model_validator

from .models import Model


class DiscoveryQuery(Model):
    kind: Literal["experiments", "episodes", "runs"] = "runs"
    filters: dict[str, str] = Field(default_factory=dict)
    search: str = Field(default="", max_length=200)
    sort: Literal["created_at", "name", "status"] = "created_at"
    descending: bool = False
    limit: int = Field(default=50, ge=1, le=1000)
    cursor: str | None = Field(default=None, max_length=2048)
    compact: bool = False
    metric_keys: list[str] = Field(default_factory=list, max_length=20)


class ViewRequest(Model):
    run_ids: list[str] = Field(min_length=1, max_length=20)
    include_ancestors: bool = True


class Boundary(Model):
    commit_seq: int = Field(ge=0)
    commit_hash: str | None
    event_seq: int = Field(ge=0)


class ReadView(Model):
    store_id: str
    revision: int = Field(ge=0)
    runs: dict[str, Boundary] = Field(min_length=1, max_length=20)


class EvidenceQuery(Model):
    kind: Literal["events", "commits", "state", "metrics", "models", "artifacts", "checkpoints", "links", "dependencies"]
    run_id: str
    view: ReadView
    filters: dict[str, str] = Field(default_factory=dict)
    start_us: int = Field(default=0, ge=0)
    end_us: int | None = Field(default=None, ge=0)
    through_commit_seq: int | None = Field(default=None, ge=0)
    descending: bool = False
    limit: int = Field(default=100, ge=1, le=1000)
    cursor: str | None = Field(default=None, max_length=2048)

    @model_validator(mode="after")
    def ordered(self):
        if self.end_us is not None and self.end_us < self.start_us:
            raise ValueError("Invalid time range")
        return self


class LineageQuery(Model):
    run_id: str
    view: ReadView
    direction: Literal["ancestors", "descendants"] = "ancestors"
    depth: int = Field(default=10, ge=1, le=100)
    limit: int = Field(default=50, ge=1, le=1000)
    cursor: str | None = Field(default=None, max_length=2048)
