"""Optional pack-owned, data-only descriptions for the recorded-results UI."""
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def readable_time(value: int, horizon: int) -> str:
    if horizon < 1_000:
        return f"{value} µs"
    if horizon < 1_000_000:
        return f"{Decimal(value) / 1000:g} ms"
    scale, unit = (3_600_000_000, "h") if horizon >= 3_600_000_000 else (60_000_000, "min") if horizon >= 60_000_000 else (1_000_000, "s")
    number = (Decimal(value) / Decimal(scale)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{number} {'seconds' if unit == 's' else unit}"


class Description(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    label: str
    description: str


class EventSection(BaseModel):
    """Plain-text projection; no HTML, storage access, or model calls."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    title: str
    fields: dict[str, str] = Field(default_factory=dict)
    items: tuple[str, ...] = ()


class EventSummary(EventSection):
    routine: bool = False
    sections: tuple[EventSection, ...] = ()
    category: str = "Other"
    participants: tuple[str, ...] = ()
    scope: str = "Researcher evidence"
    space: str | None = None
    space_details: tuple[dict[str, Any], ...] = ()
    # Only recorded events in the same commit may be grouped. Pack hints never imply causation.
    group: str | None = None
    priority: int = 0
    dimension: str = ""
    analysis: bool = False
    attention_value: int | None = None
    task_round: str | None = None  # Marks the start of a pack-owned task round.


class StateFact(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    label: str
    value: str
    subject: str | None = None
    number: int | None = None
    units: str = ""
    observed_at_us: int | None = Field(default=None, ge=0)
    chart_key: str | None = None  # Pack-defined grouping across subjects; never infer from labels/IDs.


class OutcomeTable(BaseModel):
    """Pack-owned column meanings, rendered without domain logic in the UI."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    title: str
    description: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...] = ()

    @model_validator(mode="after")
    def matching_columns(self) -> "OutcomeTable":
        if not self.columns or any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("Outcome rows must match the declared columns")
        return self


class OutcomeReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    title: str = "Run results"
    description: str = "Recorded results for the entire run."
    sections: tuple[EventSection, ...] = ()
    tables: tuple[OutcomeTable, ...] = ()


class MetricDescription(Description):
    participant: str | None = None
    comparison_group: str | None = None
    comparison_label: str | None = None
    artifact: str | None = None
    units: str
    scope: str
    metric_version: str = "1"
    display_divisor: float = Field(default=1, gt=0)
    display_units: str | None = None
    scope_json: dict[str, Any] = Field(default_factory=dict)
    parameters_json: dict[str, Any] = Field(default_factory=dict)
    horizon_json: dict[str, Any] = Field(default_factory=dict)


class PanelDescription(BaseModel):
    """A trusted installed plugin declares a data artifact and a registered viewer."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str = Field(pattern=r"^[a-z][a-z0-9_.-]*$")
    label: str = Field(min_length=1)
    artifact: str = Field(min_length=1)
    viewer: str = "table"
    schema_version: int = Field(default=1, ge=1)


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
    headline_metric: str | None = None
    featured_series: tuple[str, ...] = ()
    metric_series: dict[str, str] = Field(default_factory=dict)
    analysis_label: str = "Outcomes"
    show_routine_by_default: bool = True
    timeline_progress_series: str | None = None
    state_history_label: str = "Agent state"
    dimension_label: str = "Subject"
    attention_change_percent: float | None = Field(default=None, gt=0)
    attention_label: str = "Recorded value changed"
    panels: tuple[PanelDescription, ...] = ()

    @model_validator(mode="after")
    def unique_keys(self) -> "ScenarioPresentation":
        if not self.scenario_versions or any(len({v.key for v in items}) != len(items) for items in (self.conditions, self.metrics)):
            raise ValueError("Presentation requires supported versions and unique condition/metric keys")
        if self.headline_metric is not None and self.headline_metric not in {m.key for m in self.metrics}:
            raise ValueError("Headline metric must have a metric description")
        if len({p.key for p in self.panels}) != len(self.panels):
            raise ValueError("Panel keys must be unique")
        return self
