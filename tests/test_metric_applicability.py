from copy import deepcopy
from types import SimpleNamespace

import pytest

from quorum.core.presentation import MetricDescription, ScenarioPresentation
from quorum.packs.market.plugin import MarketPlugin
from quorum.services.presentation import outcome_metrics
from quorum.services.story import StoryService
from quorum.storage.queries import ReadView


@pytest.mark.parametrize("mode,expected,excluded", [
    ("private_values", "buyer_surplus_minor", "valuation_period"),
    ("portfolio", "valuation_period", "buyer_surplus_minor"),
    ("customer_demand", "customer_orders", "allocative_efficiency_percent"),
    (None, "traded_volume", "allocative_efficiency_percent"),
])
def test_pack_selects_configured_metrics(mode, expected, excluded):
    plugin = MarketPlugin()
    config = {"scenario_params": {mode: {"configured": True}} if mode else {}}
    original = deepcopy(config)
    keys = {m.key for m in outcome_metrics(plugin, plugin.presentation(), config)}
    assert expected in keys and excluded not in keys
    assert ("customer_orders" in keys) == (mode == "customer_demand")
    assert config == original


@pytest.mark.parametrize("case,expected", [
    ("zero", None), ("negative", None), ("absent", "No final measurement"),
    ("duplicate", "Found 2 measurements"), ("ingesting", "still being ingested"),
    ("failed", "Run is failed"), ("running", "Run is running"),
    ("definition", "definition is missing"), ("namespace", "different scenario"),
    ("name", "different scenario"), ("version", "incompatible"),
    ("scope_json", "scope, parameters or horizon"),
    ("parameters_json", "scope, parameters or horizon"),
    ("horizon_json", "scope, parameters or horizon"),
    ("recorded_reason", "No positive opportunity"), ("none", "no numeric value"),
    ("bool", "no numeric value"), ("nan", "not finite"),
    ("infinity", "not finite"), ("huge", "not finite"),
])
def test_specific_missing_reasons_and_valid_values(case, expected):
    description = MetricDescription(key="score", label="Score", description="Measured score", units="points", scope="Full run")
    presentation = ScenarioPresentation(title="Test", question="Result?", metrics=(description,))
    run = dict(id="run", experiment_id="experiment", status="completed", config_json={})
    definition = dict(id="definition", namespace="uninstalled", name="score", version="1")
    metric = dict(id="metric", metric_key="score", definition_id="definition", value_json=0,
                  missing_reason=None, scope_json={}, parameters_json={}, horizon_json={})
    rows, definitions = [metric], [definition]
    if case == "absent":
        rows = []
    elif case == "duplicate":
        rows.append(dict(metric, id="duplicate"))
    elif case == "ingesting":
        run["recording_pending"] = True
    elif case in {"failed", "running"}:
        run["status"] = case
    elif case == "definition":
        definitions = []
    elif case in {"namespace", "name", "version"}:
        definition[case] = "other"
    elif case.endswith("_json"):
        metric[case] = {"changed": True}
    elif case == "recorded_reason":
        metric["missing_reason"] = "No positive opportunity"
    else:
        metric["value_json"] = {"zero": 0, "negative": -3, "none": None, "bool": True,
                               "nan": float("nan"), "infinity": float("inf"), "huge": 10**1000}[case]
    store = SimpleNamespace(get_experiment=lambda _: {"scenario": "uninstalled"},
        query_evidence=lambda _: SimpleNamespace(items=rows, next_cursor=None),
        get_metric_definitions=lambda _: definitions)
    explorer = SimpleNamespace(storage=store, context={"limits": {"max_page_size": 100}})
    view = ReadView(store_id="test", revision=0, runs={"run": dict(commit_seq=0, commit_hash=None, event_seq=0)})
    outcome = StoryService(explorer).metric_outcomes(run, presentation, view, "uninstalled")[0]
    if expected is None:
        assert outcome["value"] == metric["value_json"] and outcome["reason"] is None
    else:
        assert outcome["value"] is None and expected in outcome["reason"]


def test_optional_hook_keeps_other_packs_and_supports_empty_selection():
    plugin = MarketPlugin()
    presentation = plugin.presentation()
    assert outcome_metrics(object(), presentation, {}) == presentation.metrics
    assert outcome_metrics(SimpleNamespace(applicable_metrics=lambda _: set()), presentation, {}) == ()


def test_mixed_run_selection_does_not_leak_between_conditions():
    plugin = MarketPlugin()
    presentation = plugin.presentation()
    configs = [{"scenario_params": {mode: {"enabled": True}}}
               for mode in ("private_values", "customer_demand", "portfolio", "private_values")]
    selected = [{m.key for m in outcome_metrics(plugin, presentation, config)} for config in configs]
    assert selected[0] == selected[3]
    assert "buyer_surplus_minor" in selected[0] and "customer_orders" not in selected[0]
    assert "customer_orders" in selected[1] and "buyer_surplus_minor" not in selected[1]
    assert "valuation_period" in selected[2] and "customer_orders" not in selected[2]
