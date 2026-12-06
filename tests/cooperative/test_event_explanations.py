"""Readable pack explanations must preserve evidence, uncertainty and compact views."""
from copy import deepcopy
from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.packs.cooperative.plugin import CooperativePlugin
from quorum.packs.cooperative.presentation import event_summary, violation_text
from quorum.services.overview import compact_event


@pytest.mark.parametrize(("code", "text"), [
    ("deadline:C:7>3", "Job C finishes at task time 7, after its deadline of 3."),
    ("dependency:B->C", "Job C starts before prerequisite B finishes."),
    ("capacity:4:3>2", "At task time 4, jobs require 3 resource units; only 2 are available."),
    ("count:A:0", "Job A appears 0 times in the schedule; it must appear exactly once."),
    ("unknown:X", "Job X is not part of the task."),
    ("negative_start:A", "Job A starts before task time zero."),
    ("new:code", "Evaluator reported: new:code"),
])
def test_violation_explanations(code, text):
    assert violation_text(code) == text


def test_missing_results_and_reasons_are_not_invented():
    selected = event_summary("cooperative.evaluate", {"worker": "critical", "round": 1})
    assert selected.fields["Reason"] == "The selection reason was not recorded."
    checked = event_summary("cooperative.checked", {"result": {"fields": {}}})
    assert "cannot be established" in checked.fields["What happened"]
    assert "Feasible" not in checked.fields
    assert event_summary("unrelated.event", {}) is None
    assert event_summary("cooperative.", {}) is not None


def test_recorded_events_have_readable_content_in_compact_space_messages():
    config = load_config(Path("configs/cooperative.yaml"))
    plugin = CooperativePlugin()
    engine = plugin.build(config)
    engine.run()
    kinds, evaluations, messages = set(), [], []
    for event in engine.events:
        encoded = engine.registry.codec.encode(event)
        original = deepcopy(encoded)
        if event.kind.startswith("cooperative."):
            summary = plugin.event_summary(event.kind, encoded["fields"]["payload"]["fields"], config.model_dump())
            assert summary.fields["What happened"]
            assert list(summary.fields)[0] == "What happened"
            kinds.add(event.kind)
            if event.kind == "cooperative.checked":
                evaluations.append(summary)
            if event.kind == "cooperative.submit":
                assert "Method" in summary.fields
        if event.kind in {"core.space_write", "core.space_source", "core.space_projected"}:
            row = compact_event({"type": event.kind, "payload_json": {"engine_event": encoded}},
                                config.model_dump(), plugin, {})
            assert "sections" not in row["presentation"]
            assert row["presentation"]["fields"]["What happened"]
            assert "not proof of receipt" in row["presentation"]["fields"]["Delivery"]
            messages.append(row)
        assert encoded == original
    assert messages
    assert {"cooperative.assign", "cooperative.submit", "cooperative.request_review",
            "cooperative.review", "cooperative.evaluate", "cooperative.checked",
            "cooperative.finish", "cooperative.progress"} <= kinds
    assert "after its deadline" in evaluations[0].fields["Result"]
    assert evaluations[-1].fields["Result"] == "Feasible schedule; optimality is not established."
    assert "requested revisions" not in str(evaluations[0])
