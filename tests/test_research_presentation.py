from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from quorum.core.presentation import MetricDescription, ScenarioPresentation
from quorum.core.research_presentation import ResearchView, ViewDefinition
from quorum.services.research_presentation import research_view


def fixture():
    def metric(key):
        return MetricDescription(key=key, label=key.title(), description="Recorded measurement", units="items", scope="Full run")
    presentation = ScenarioPresentation(title="Results", question="What was accomplished?", metrics=(metric("a"), metric("b"), metric("c")), headline_metric="a")
    rows = [{**m.model_dump(), "value": v, "metric_id": f"record-{m.key}", "reason": None if v is not None else "Not recorded"}
            for m, v in zip(presentation.metrics, [0, -3, None], strict=True)]
    return presentation, {"id": "run", "config_json": {"scenario": "external"}}, rows


def test_legacy_and_native_priorities_keep_scientific_values_and_scope():
    p, run, rows = fixture()
    legacy = research_view(SimpleNamespace(), p, run, "1", rows, 7)
    assert legacy is not None
    assert legacy.sections[0].model_ref == "a"
    assert legacy.models[0].value == 0
    assert legacy.models[1].value == -3
    assert legacy.models[2].value is None and legacy.models[2].reason == "Not recorded"
    assert legacy.models[1].evidence.id == "record-b"
    native = research_view(SimpleNamespace(research_view=lambda _: ViewDefinition(question="Did B change?", primary_metric="b", context_metrics=("a",))), p, run, "1", rows, 7)
    assert native is not None and native.question == "Did B change?"
    assert [s.model_ref for s in native.sections] == ["b", "a", "c"]
    assert [s.priority for s in native.sections] == ["primary", "context", "advanced"]
    assert native.models == legacy.models
    assert native.run_id == "run" and native.revision == "7"
    assert ResearchView.model_validate_json(native.model_dump_json()) == native


def test_invalid_optional_capability_falls_back_without_trusting_pack_reference():
    p, run, rows = fixture()
    native = research_view(SimpleNamespace(research_view=lambda _: ViewDefinition(question="Bad", primary_metric="missing")), p, run, "1", rows, 7)
    assert native is not None and native.question == p.question
    assert native.sections[0].model_ref == "a"


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), "0"])
def test_incorrect_values_do_not_create_semantic_answers(value):
    p, run, rows = fixture()
    rows[0]["value"] = value
    assert research_view(SimpleNamespace(), p, run, "1", rows, 7) is None


def test_invalid_references_and_duplicate_sections_fail_closed():
    p, run, rows = fixture()
    view = research_view(SimpleNamespace(), p, run, "1", rows, 7)
    assert view is not None
    data = view.model_dump_json()
    import json
    candidate = json.loads(data)
    candidate["sections"][0]["model_ref"] = "unknown"
    with pytest.raises(ValidationError):
        ResearchView.model_validate_json(json.dumps(candidate))
    candidate = json.loads(data)
    candidate["sections"][0]["disclosure"] = "on_demand"
    with pytest.raises(ValidationError):
        ResearchView.model_validate_json(json.dumps(candidate))


def test_capabilities_reference_only_declared_panels():
    from quorum.core.research_presentation import PanelSlot, UiCapabilities
    from quorum.services.research_presentation import capabilities

    p, run, _ = fixture()
    slot = PanelSlot(key="other.unknown", placement="timeline")
    with pytest.raises(ValidationError):
        UiCapabilities(panel_slots=(slot, slot))
    fake = SimpleNamespace(ui_capabilities=lambda _: UiCapabilities(panel_slots=(slot,)))
    assert capabilities(fake, p, run["config_json"]) == UiCapabilities()
