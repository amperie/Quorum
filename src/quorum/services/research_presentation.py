"""Adapt already verified v1 metrics into the independently versioned research view."""
from typing import Any

from pydantic import ValidationError

from quorum.core.extensions import ScenarioPlugin
from quorum.core.presentation import ScenarioPresentation
from quorum.core.research_presentation import (
    EvidenceReference,
    MetricModel,
    ResearchView,
    Section,
    UiCapabilities,
    ViewDefinition,
)


def capabilities(plugin: ScenarioPlugin, presentation: ScenarioPresentation,
                 config: dict[str, Any]) -> UiCapabilities:
    try:
        declared = getattr(plugin, "ui_capabilities", lambda _: None)(config)
        if declared is not None:
            candidate = UiCapabilities.model_validate(declared)
            if {slot.key for slot in candidate.panel_slots} <= {p.key for p in presentation.panels}:
                return candidate
    except (ValidationError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return UiCapabilities()


def research_view(plugin: ScenarioPlugin, presentation: ScenarioPresentation,
                  run: dict[str, Any], recorded_version: str, outcomes: list[dict[str, Any]],
                  revision: int) -> ResearchView | None:
    """The host binds scope, source and values; the pack may choose priorities only."""
    if not outcomes:
        return None  # Preserve v1 artifact-only research stories; do not invent metric answers.
    try:
        definition = ViewDefinition(question=presentation.question, primary_metric=presentation.headline_metric)
    except ValidationError:
        return None
    try:
        native = getattr(plugin, "research_view", lambda _: None)(run["config_json"])
        if native is not None:
            candidate = ViewDefinition.model_validate(native)
            requested = {candidate.primary_metric, *candidate.context_metrics} - {None}
            if requested <= {metric.key for metric in presentation.metrics} and requested <= {o["key"] for o in outcomes}:
                definition = candidate
    except (ValidationError, ValueError, TypeError, KeyError, AttributeError):
        pass  # Invalid optional capability cannot suppress v1 evidence.
    try:
        models = tuple(MetricModel(
            id=o["key"], label=o["label"], description=o["description"], scope=o["scope"],
            value=o["value"], reason=o.get("reason"), unit=o["units"],
            display_unit=o.get("display_units"), display_divisor=o.get("display_divisor", 1),
            metric_version=o["metric_version"],
            evidence=EvidenceReference(kind="metric", id=o["metric_id"], label="Recorded metric")
                if o.get("metric_id") else None,
        ) for o in outcomes)
        sections = tuple(Section(id=f"metric:{m.id}", model_ref=m.id,
            priority="primary" if m.id == definition.primary_metric else
                "context" if m.id in definition.context_metrics else "advanced",
            disclosure="default" if m.id == definition.primary_metric or
                m.id in definition.context_metrics else "on_demand") for m in models)
        order = {key: index for index, key in enumerate((definition.primary_metric, *definition.context_metrics))}
        return ResearchView(scenario=run["config_json"]["scenario"], recorded_version=recorded_version,
            run_id=run["id"], revision=str(revision), question=definition.question,
            limitations=definition.limitations, ui=capabilities(plugin, presentation, run["config_json"]), models=models,
            sections=tuple(sorted(sections, key=lambda s: order.get(s.model_ref, len(order)))))
    except (ValidationError, ValueError, TypeError, KeyError, AttributeError):
        return None
