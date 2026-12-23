"""HTTP DTOs; no physical storage locations are part of this contract."""

from typing import Any, Literal

from pydantic import Field

from quorum.storage.models import Model


class DiscoveryParams(Model):
    filters: str = Field(default="{}", max_length=4000)
    search: str = Field(default="", max_length=200)
    sort: Literal["created_at", "name", "status"] = "created_at"
    descending: bool = False
    limit: int = Field(default=50, ge=1, le=1000)
    cursor: str | None = Field(default=None, max_length=2048)
    compact: bool = False
    metric_keys: list[str] = Field(default_factory=list, max_length=20)


class EvidenceParams(Model):
    view: str = Field(max_length=16000)
    filters: str = Field(default="{}", max_length=4000)
    start_us: int = Field(default=0, ge=0)
    end_us: int | None = Field(default=None, ge=0)
    through_commit_seq: int | None = Field(default=None, ge=0)
    descending: bool = False
    limit: int = Field(default=100, ge=1, le=1000)
    cursor: str | None = Field(default=None, max_length=2048)


class ViewParams(Model):
    view: str = Field(max_length=16000)


class AnalysisParams(ViewParams):
    flow: Literal["all", "agents", "updates"] = "all"
    space_id: str | None = Field(default=None, max_length=256)
    routine: bool = True
    kind: str | None = Field(default=None, max_length=120)
    actor_id: str | None = Field(default=None, max_length=256)
    start_us: int = Field(default=0, ge=0)
    end_us: int | None = Field(default=None, ge=0)
    cursor: str | None = Field(default=None, max_length=2048)
    limit: int = Field(default=100, ge=1, le=1000)


class PanelParams(ViewParams):
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=25, ge=1, le=50)
    focus: str | None = Field(default=None, min_length=1, max_length=200)


class SeriesParams(ViewParams):
    metric_key: str = Field(min_length=1, max_length=200)
    start_us: int = Field(default=0, ge=0)
    end_us: int | None = Field(default=None, ge=0)
    points: int = Field(default=500, ge=2, le=10000)
    exact: bool = False


class LineageParams(ViewParams):
    direction: Literal["ancestors", "descendants"] = "ancestors"
    depth: int = Field(default=10, ge=1, le=100)
    limit: int = Field(default=50, ge=1, le=1000)
    cursor: str | None = Field(default=None, max_length=2048)


class Envelope(Model):
    data: Any
    meta: dict[str, Any]
    page: dict[str, Any] | None = None


COUNTERS = {"sim_time_us", "time_us", "requested_time_us", "start_us", "end_us", "start_time_us", "end_time_us", "due_time_us",
            "seq", "sequence", "phase", "commit_seq", "source_commit_seq", "event_seq", "last_commit_seq",
            "inherited_through_seq", "revision", "horizon", "decision_index", "input_tokens", "output_tokens"}


def wire(value: Any, field: str = "") -> Any:
    if isinstance(value, dict):
        return {key: wire(item, key) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [wire(item) for item in value]
    if type(value) is int and (field in COUNTERS or abs(value) > 2**53 - 1):
        return str(value)
    return value
