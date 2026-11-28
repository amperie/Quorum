"""Optional pack-owned, data-only descriptions for the recorded-results UI."""
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Description(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    label: str
    description: str


class MetricDescription(Description):
    units: str
    scope: str
    metric_version: str = "1"
    scope_json: dict[str, Any] = Field(default_factory=dict)
    parameters_json: dict[str, Any] = Field(default_factory=dict)
    horizon_json: dict[str, Any] = Field(default_factory=dict)


class ScenarioPresentation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = 1
    scenario_versions: tuple[str, ...] = ("1",)
    title: str
    question: str
    conditions: tuple[Description, ...] = ()
    metrics: tuple[MetricDescription, ...] = ()
    event_labels: dict[str, str] = Field(default_factory=dict)
    summary_artifact: str | None = None

    @model_validator(mode="after")
    def unique_keys(self) -> "ScenarioPresentation":
        if not self.scenario_versions or any(len({v.key for v in items}) != len(items) for items in (self.conditions, self.metrics)):
            raise ValueError("Presentation requires supported versions and unique condition/metric keys")
        return self
