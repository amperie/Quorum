"""Storage-neutral analysis contracts shared by every scenario pack."""
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AnalysisContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False)


class PublicationPolicy(AnalysisContract):
    """Retention and query materialization are independent of simulation behavior."""
    version: Literal[1] = 1
    retention: Literal["full"] = "full"
    materialization: Literal["critical", "full"] = "critical"


class AnalysisRecord(AnalysisContract):
    namespace: str = Field(min_length=1, max_length=120, pattern=r"^[a-z][a-z0-9_.-]*$")
    version: str = Field(default="1", min_length=1, max_length=40)
    kind: str = Field(min_length=1, max_length=120)
    entity_id: str = Field(min_length=1, max_length=256)
    time_us: int = Field(ge=0)
    source_commit_seq: int = Field(ge=0)
    actor_id: str | None = None
    space_id: str | None = None
    access_class: Literal["researcher-only", "public", "agent-private", "monitor-visible"] = "researcher-only"
    subject_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def private_subject(self) -> Self:
        if self.access_class == "agent-private" and not self.subject_id:
            raise ValueError("Private analysis records require a subject")
        return self


class MetricSample(AnalysisContract):
    metric_key: str = Field(min_length=1, max_length=256)
    metric_version: str = Field(default="1", min_length=1, max_length=40)
    time_us: int = Field(ge=0)
    source_commit_seq: int = Field(ge=0)
    participant: str | None = None
    units: str = Field(default="", max_length=120)
    value: int | float | None = None
    missing_reason: str | None = None
    expected_low: int | float | None = None
    expected_high: int | float | None = None
    explanation: str | None = None
    round_index: int | None = Field(default=None, ge=0)
    event_id: str | None = None

    @model_validator(mode="after")
    def measured_or_missing(self) -> Self:
        if (self.value is None) != bool(self.missing_reason):
            raise ValueError("Provide a metric value or an explicit missing reason")
        if (self.expected_low is None) != (self.expected_high is None):
            raise ValueError("Expected ranges require both bounds")
        if self.expected_low is not None and self.expected_high is not None and self.expected_low > self.expected_high:
            raise ValueError("Expected range is reversed")
        return self


class PublicationCoverage(AnalysisContract):
    version: Literal[1] = 1
    source_commit_seq: int = Field(ge=0)
    source_commit_hash: str | None = None
    critical: Literal["pending", "available", "failed"] = "pending"
    archive: Literal["pending", "verified", "failed"] = "pending"
    history: Literal["archived", "materializing", "materialized", "failed"] = "archived"
    error: str | None = None

    @model_validator(mode="after")
    def boundary(self) -> Self:
        if bool(self.source_commit_seq) != bool(self.source_commit_hash):
            raise ValueError("Publication requires a complete source boundary")
        return self


class AnalysisContent(AnalysisContract):
    key: str = Field(pattern=r"^[a-f0-9]{64}$")
    value: Any
    access_class: Literal["researcher-only", "public", "agent-private", "monitor-visible"] = "researcher-only"
    subject_id: str | None = None

    @model_validator(mode="after")
    def private_subject(self) -> Self:
        if self.access_class == "agent-private" and not self.subject_id:
            raise ValueError("Private content requires a subject")
        return self


class AnalysisDocument(AnalysisContract):
    version: Literal[1] = 1
    run_id: str
    source_commit_seq: int = Field(ge=0)
    source_commit_hash: str | None
    records: list[AnalysisRecord] = Field(default_factory=list)
    metrics: list[MetricSample] = Field(default_factory=list)
    contents: list[AnalysisContent] = Field(default_factory=list)
    artifacts: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def boundary(self) -> Self:
        PublicationCoverage(source_commit_seq=self.source_commit_seq, source_commit_hash=self.source_commit_hash)
        if (any(row.source_commit_seq > self.source_commit_seq for row in self.records)
                or any(sample.source_commit_seq > self.source_commit_seq for sample in self.metrics)):
            raise ValueError("Analysis evidence exceeds its published boundary")
        records = [(r.namespace, r.version, r.kind, r.entity_id, r.source_commit_seq) for r in self.records]
        metrics = [(r.metric_key, r.metric_version, r.participant, r.time_us) for r in self.metrics]
        if len(set(records)) != len(records) or len(set(metrics)) != len(metrics):
            raise ValueError("Duplicate analysis identity")
        if len({c.key for c in self.contents}) != len(self.contents):
            raise ValueError("Duplicate analysis content")
        keys = {c.key for c in self.contents}
        if any(r.payload.get("content_key") and r.payload["content_key"] not in keys for r in self.records):
            raise ValueError("Analysis references missing content")
        return self
