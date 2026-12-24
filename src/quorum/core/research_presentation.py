"""Public data-only research presentation contract (independent of v1 and storage)."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Key = Annotated[str, Field(min_length=1, max_length=256)]
Label = Annotated[str, Field(min_length=1, max_length=300)]
Text = Annotated[str, Field(min_length=1, max_length=8000)]
Number = Annotated[int | float, Field(allow_inf_nan=False)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, json_schema_serialization_defaults_required=True)


class RegisteredView(Contract):
    key: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.-]*[.][a-z0-9_.-]+$", max_length=120)]
    label: Label


class PanelSlot(Contract):
    key: Key
    placement: Literal["timeline", "results", "hidden"]


class UiCapabilities(Contract):
    """Slots in the host; only trusted registered components may fill extension slots."""

    panel_slots: tuple[PanelSlot, ...] = Field(default=(), max_length=40)
    run_extension: RegisteredView | None = None
    experiment_extension: RegisteredView | None = None

    @model_validator(mode="after")
    def unique(self) -> "UiCapabilities":
        if len({slot.key for slot in self.panel_slots}) != len(self.panel_slots):
            raise ValueError("Panel placements must identify each panel at most once")
        return self


class ViewDefinition(Contract):
    """Optional pack-owned priorities; references must be declared by v1 metrics."""

    question: Text
    primary_metric: Key | None = None
    context_metrics: tuple[Key, ...] = Field(default=(), max_length=4)
    limitations: tuple[Text, ...] = Field(default=(), max_length=8)

    @model_validator(mode="after")
    def unique(self) -> "ViewDefinition":
        keys = (self.primary_metric, *self.context_metrics) if self.primary_metric else self.context_metrics
        if len(set(keys)) != len(keys):
            raise ValueError("Question view requires unique metric references")
        return self


class EvidenceReference(Contract):
    kind: Literal["metric", "artifact"]
    id: Key
    label: Label


class MetricModel(Contract):
    id: Key
    type: Literal["metric"] = "metric"
    label: Label
    description: Text
    scope: Label
    value: Number | None
    reason: Text | None = None
    unit: str = Field(max_length=128)
    display_unit: str | None = Field(default=None, max_length=128)
    display_divisor: Annotated[float, Field(gt=0, allow_inf_nan=False)] = 1
    metric_version: Key
    evidence: EvidenceReference | None = None

    @model_validator(mode="after")
    def value_or_reason(self) -> "MetricModel":
        if (self.value is None) != (self.reason is not None):
            raise ValueError("A metric has a numeric value or an explicit unavailable reason, not both")
        if self.unit == "boolean" and self.value not in (None, 0, 1):
            raise ValueError("A boolean measurement must explicitly record zero or one")
        if self.value is not None and self.evidence is None:
            raise ValueError("A recorded numeric value requires an evidence reference")
        return self


class Section(Contract):
    id: Key
    intent: Literal["show_metric"] = "show_metric"
    model_ref: Key
    priority: Literal["primary", "context", "advanced"]
    disclosure: Literal["default", "on_demand"]


class ResearchView(Contract):
    api: Literal["quorum.presentation/2"] = "quorum.presentation/2"
    scenario: Key
    recorded_version: Key
    run_id: Key
    revision: Annotated[str, Field(pattern=r"^(0|[1-9][0-9]*)$", max_length=40)]
    view: Literal["overview"] = "overview"
    question: Text
    limitations: tuple[Text, ...] = Field(default=(), max_length=8)
    ui: UiCapabilities = Field(default_factory=UiCapabilities)
    models: tuple[MetricModel, ...] = Field(max_length=200)
    sections: tuple[Section, ...] = Field(max_length=200)

    @model_validator(mode="after")
    def references(self) -> "ResearchView":
        ids = {m.id for m in self.models}
        refs = [s.model_ref for s in self.sections]
        if len(ids) != len(self.models) or len({s.id for s in self.sections}) != len(self.sections):
            raise ValueError("Duplicate model or section identity")
        if len(set(refs)) != len(refs) or set(refs) != ids:
            raise ValueError("Sections must reference each model exactly once")
        if sum(s.priority == "primary" for s in self.sections) > 1:
            raise ValueError("Only one primary answer is permitted")
        if sum(s.priority == "context" for s in self.sections) > 4:
            raise ValueError("At most four supporting metrics are permitted")
        if any((s.priority == "advanced") != (s.disclosure == "on_demand") for s in self.sections):
            raise ValueError("Advanced evidence must be disclosed on demand")
        return self
