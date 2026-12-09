"""Portable records; deployment configuration never belongs in scientific records."""

import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def uid():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def digest(value):
    return sha256(canonical(value)).hexdigest()


def validate_scientific_config(config):
    if "storage" in config:
        raise ValueError("Scientific config must exclude deployment/storage settings")
    def inspect(value):
        if isinstance(value, dict):
            if {str(k).lower() for k in value} & {"password", "api_key", "access_key", "secret_key", "authorization", "client_secret", "private_key"}:
                raise ValueError("Credentials must remain in the configured secrets file")
            for child in value.values():
                inspect(child)
        elif isinstance(value, list):
            for child in value:
                inspect(child)
    inspect(config)
    canonical(config)


def validate_artifact_bytes(spec, content):
    if spec["kind"] not in {"checkpoint_manifest", "trace_manifest"}:
        return
    try:
        manifest = json.loads(content)
        if manifest["schema_version"] != 1 or set(manifest) - {"schema_version", "artifacts", "components"}:
            raise ValueError()
        references = [str(UUID(str(value))) for value in manifest["artifacts"]]
        if len(references) != len(set(references)) or set(references) != set(spec["dependencies"]):
            raise ValueError()
    except (ValueError, KeyError, TypeError, UnicodeError):
        raise ValueError("Manifest must use schema 1 and register every artifact dependency") from None


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True, revalidate_instances="always",
                              populate_by_name=True, allow_inf_nan=False)


class Record(Model):
    id: str = Field(default_factory=uid)
    schema_version: Literal[1] = 1
    created_at: str = Field(default_factory=now)

    @field_validator("id")
    @classmethod
    def valid_id(cls, value):
        return str(UUID(value))


class Root(Record):
    revision: int = Field(default=1, ge=1)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class Experiment(Root):
    name: str = Field(min_length=1)
    version: str = "1"
    scenario: str
    scenario_version: str = "1"
    config_json: dict[str, Any] = Field(default_factory=dict)
    frozen_at: str | None = None


class Episode(Root):
    experiment_id: str
    episode_key: str
    seed: str
    population_hash: str = ""
    campaign_kind: Literal["campaign", "clean"] = "clean"
    template_id: str | None = None
    split: str = "train"


Status = Literal["queued", "running", "completed", "failed", "cancelled", "incomplete", "deleting"]
Access = Literal["public", "agent-private", "monitor-visible", "researcher-only"]


class Run(Root):
    experiment_id: str
    episode_id: str
    name: str = ""
    arm: str = "default"
    continuation_seed: str = "0"
    execution_mode: Literal["fresh", "replay"] = "fresh"
    status: Status = "queued"
    recording_pending: bool = False
    recording_host: str | None = None
    recording_error: str | None = None
    config_json: dict[str, Any] = Field(default_factory=dict)
    code_fingerprint: str = ""
    dependency_versions_json: dict = Field(default_factory=dict)
    models_json: dict = Field(default_factory=dict)
    capabilities_json: dict = Field(default_factory=dict)
    clock_json: dict = Field(default_factory=lambda: {"unit": "microseconds"})
    horizon: int = Field(default=0, ge=0)
    started_at: str | None = None
    finished_at: str | None = None
    last_commit_seq: int = 0
    last_commit_hash: str | None = None
    error_json: dict | None = None


class Owner(Model):
    kind: Literal["run", "experiment", "analysis"]
    id: str


class ArtifactSpec(Record):
    owner: Owner
    logical_name: str = Field(min_length=1, max_length=200)
    kind: str = "attachment"
    media_type: str = "application/octet-stream"
    content_schema_version: str = "1"
    access_class: Access = "researcher-only"
    subject_id: str | None = None
    metadata_json: dict = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)

    @field_validator("dependencies")
    @classmethod
    def unique_dependencies(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("Artifact dependencies must be unique")
        return values

    @model_validator(mode="after")
    def private_subject(self):
        if self.access_class == "agent-private" and not self.subject_id:
            raise ValueError("Private artifacts require a subject")
        return self


class ArtifactSlice(Model):
    offset: int = Field(ge=0, strict=True)
    stored_size_bytes: int = Field(gt=0, strict=True)
    encoding: Literal["identity", "gzip", "gzip-records-v1"]
    stored_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ArtifactProjection(Model):
    offset: int = Field(ge=0, strict=True)
    source_size_bytes: int = Field(ge=0, strict=True)
    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Artifact(ArtifactSpec):
    experiment_id: str | None = None
    owner_prefix: str | None = None
    blob_id: str
    sha256: str
    size_bytes: int = Field(ge=0)
    storage_slice: ArtifactSlice | None = None
    storage_projection: ArtifactProjection | None = None


class Event(Record):
    sim_time_us: int = Field(ge=0)
    phase: int = Field(default=0, ge=0)
    actor_id: str | None = None
    space_id: str | None = None
    type: str
    command_id: str | None = None
    access_class: Access = "researcher-only"
    payload_json: dict = Field(default_factory=dict)
    payload_artifact_id: str | None = None
    source_event_ids: list[str] = Field(default_factory=list)

    @field_validator("source_event_ids")
    @classmethod
    def unique_sources(cls, values):
        if len(values) != len(set(values)):
            raise ValueError("Event sources must be unique")
        return values


class CommitBatch(Model):
    run_id: str
    seq: int = Field(ge=1)
    previous_hash: str | None = None
    expected_revision: int = Field(ge=1)
    sim_time_us: int = Field(ge=0)
    phase: int = Field(default=0, ge=0)
    state_hash: str = Field(min_length=1)
    record_json: dict = Field(default_factory=dict)
    events: list[Event] = Field(default_factory=list)
    artifact_ids: list[str] = Field(default_factory=list)
    model_call_ids: list[str] = Field(default_factory=list)


class ModelCall(Record):
    run_id: str
    actor_id: str
    decision_index: int = Field(ge=0)
    purpose: str
    attempt: int = Field(default=1, ge=1)
    request_hash: str
    provider: str
    model_version: str
    sampling_json: dict = Field(default_factory=dict)
    prompt_version: str = "1"
    status: Literal["success", "timeout", "provider_error", "schema_error", "budget_exhausted"]
    request_artifact_id: str
    response_artifact_id: str | None = None
    error_json: dict | None = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    cost: str | None = None
    currency: str | None = None
    pricing_provenance_json: dict | None = None
    duration_ms: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def complete_result(self):
        if self.status == "success" and self.response_artifact_id is None:
            raise ValueError("Successful calls require a recorded response")
        if self.cost is not None:
            try:
                cost = Decimal(self.cost)
            except InvalidOperation:
                raise ValueError("Invalid recorded cost") from None
            if not cost.is_finite() or cost < 0 or not self.currency:
                raise ValueError("Cost requires a finite nonnegative value and currency")
        return self


class Checkpoint(Record):
    run_id: str
    commit_seq: int = Field(ge=1)
    sim_time_us: int = Field(ge=0)
    state_hash: str
    manifest_artifact_id: str
    component_versions_json: dict = Field(default_factory=dict)
    capabilities_json: dict = Field(default_factory=dict)
    completeness: Literal["complete", "incomplete"] = "complete"
    label: str | None = None


class StateRecord(Record):
    run_id: str
    commit_seq: int = Field(ge=1)
    sim_time_us: int = Field(ge=0)
    phase: int = Field(default=0, ge=0)
    kind: str
    subject_id: str | None = None
    access_class: Access = "researcher-only"
    artifact_id: str
    base_state_id: str | None = None


class MetricDefinition(Record):
    namespace: str
    name: str
    version: str
    code_hash: str
    units: str
    direction: Literal["higher", "lower", "neutral"] = "neutral"
    access_class: Access = "researcher-only"
    schema_spec: dict = Field(default_factory=dict, alias="schema_json")


class MetricResult(Record):
    run_id: str
    definition_id: str
    metric_key: str
    parameters_json: dict = Field(default_factory=dict)
    scope_json: dict = Field(default_factory=dict)
    horizon_json: dict = Field(default_factory=dict)
    role: Literal["primary", "guardrail", "secondary"] = "secondary"
    value_json: Any = None
    missing_reason: str | None = None
    source_commit_seq: int = Field(ge=1)
    series_artifact_id: str | None = None

    @model_validator(mode="after")
    def missingness(self):
        if (self.value_json is None) == (self.missing_reason is None):
            raise ValueError("Provide a value or a missing reason, exclusively")
        return self


class Analysis(Root):
    name: str
    query_json: dict = Field(default_factory=dict)
    alignment_json: dict = Field(default_factory=dict)
    pairing_json: dict = Field(default_factory=dict)
    method_json: dict = Field(default_factory=dict)
    metric_versions_json: dict = Field(default_factory=dict)
    result_json: dict = Field(default_factory=dict)
    counts_json: dict = Field(default_factory=dict)
    exclusions_json: dict = Field(default_factory=dict)
    code_hash: str
    inputs: dict[str, int]  # run ID -> pinned commit sequence


class Receipt(Model):
    operation_id: str
    state: Literal["pending", "succeeded", "blocked", "failed"] = "succeeded"
    result: dict = Field(default_factory=dict)


class RunQuery(Model):
    filters: dict[str, str] = Field(default_factory=dict)
    sort: Literal["created_at", "name", "status"] = "created_at"
    descending: bool = False
    limit: int = Field(default=100, ge=1)
    cursor: str | None = None

    @field_validator("filters")
    @classmethod
    def identity_filters(cls, filters):
        return {k: str(UUID(v)) if k in {"experiment_id", "episode_id"} else v for k, v in filters.items()}


class EventQuery(Model):
    run_id: str
    after_seq: int = Field(default=0, ge=0)
    through_seq: int | None = Field(default=None, ge=0)
    start_us: int = Field(default=0, ge=0)
    end_us: int | None = Field(default=None, ge=0)
    actor_id: str | None = None
    space_id: str | None = None
    type: str | None = None
    limit: int = Field(default=100, ge=1)

    @field_validator("run_id")
    @classmethod
    def identity(cls, value):
        return str(UUID(value))

    @model_validator(mode="after")
    def ordered(self):
        if self.end_us is not None and self.end_us < self.start_us:
            raise ValueError("Invalid time range")
        return self


class Page(Model):
    items: list[dict]
    next_cursor: str | None = None
    high_water: int | None = None


class AccessContext(Model):
    role: Literal["researcher", "agent", "monitor", "public"] = "researcher"
    subject_id: str | None = None


class DeletePlan(Model):
    store_id: str
    revision: int
    runs: list[str] = Field(default_factory=list)
    experiments: list[str] = Field(default_factory=list)
    analyses: list[str] = Field(default_factory=list)
    artifacts: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    fingerprint: str


def canonical_commit_hash(record, *, hash_value=digest):
    scientific = {k: record[k] for k in CommitBatch.model_fields if k not in {"run_id", "expected_revision"}}
    scientific["events"] = [{k: v for k, v in event.items() if k not in {"id", "created_at"}}
                            for event in scientific["events"]]
    return hash_value(scientific)
