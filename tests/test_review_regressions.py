from pathlib import Path

from quorum.core.recording import replay_compatible, replay_fingerprint


def test_replay_identity_excludes_web_but_includes_execution(tmp_path, monkeypatch):
    files = ["core/engine.py", "runner.py", "bootstrap.py", "services/engine_runs.py", "services/engine_recording.py", "services/branching.py", "web/app.py"]
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# original")
    original = replay_fingerprint(tmp_path)
    (tmp_path / "web/app.py").write_text("# UI edit")
    assert replay_fingerprint(tmp_path) == original
    (tmp_path / "core/engine.py").write_text("# engine edit")
    assert replay_fingerprint(tmp_path) != original
    monkeypatch.setattr("quorum.core.recording.code_fingerprint", lambda: "broad-new")
    monkeypatch.setattr("quorum.core.recording.replay_fingerprint", lambda: "scoped")
    assert replay_compatible({"code_hash": "broad-old", "replay_hash": "scoped"})
    assert not replay_compatible({"code_hash": "broad-old"})
    assert replay_compatible({"code_hash": "broad-new"})
    assert not replay_compatible({"code_hash": "broad-new", "replay_hash": None})


def test_generic_ui_has_no_market_config_or_headline_key():
    for name in ("frontend/src/core.js", "frontend/src/discovery.tsx", "frontend/src/format.ts", "src/quorum/services/navigation.py"):
        source = Path(name).read_text()
        assert "allocative_efficiency_percent" not in source
        assert 'scenario!=="market"' not in source
        assert "scenario_params" not in source


def test_headline_is_pack_owned_and_currency_metadata_is_explicit(monkeypatch):
    from quorum.core.presentation import MetricDescription, ScenarioPresentation
    from quorum.packs.market.plugin import MarketPlugin
    from quorum.services.navigation import headline
    presentation = ScenarioPresentation(title="Custom", question="How much?", headline_metric="custom.score",
        metrics=(MetricDescription(key="custom.score", label="Score", description="Recorded score", units="points", scope="Full run"),))
    monkeypatch.setattr("quorum.services.navigation.presentation_for", lambda *args: (None, presentation))
    assert headline({"scenario": "external"})["key"] == "custom.score"
    plugin = MarketPlugin()
    assert plugin.outcome_display({"scenario_params": {"instruments": [{"currency": "USD"}]}}, "currency minor units") == {"display_divisor": 100, "display_units": "USD"}
    assert plugin.outcome_display({"scenario_params": {"instruments": [{"currency": "EUR"}]}}, "currency minor units") == {}


def test_e1_companion_outcomes_keep_missing_values_and_original_primary(monkeypatch):
    from quorum.experiments.e1 import presentation
    monkeypatch.setattr(presentation, "metric_problem", lambda *args: None)
    record = {"run": {"arm": "campaign_control", "id": "r", "status": "completed"},
              "metrics": {"deviation_minor": 0.2, "sample_count": 34, "target_pnl_minor": -4135}, "artifact_id": "a"}
    result = presentation.summarize([record])
    outcomes = {o["label"]: o for o in result["outcomes"]["r"]}
    assert outcomes["Average price deviation"]["value"] == 0.002
    assert outcomes["Target P&L"]["value"] == -4135
    assert outcomes["Target P&L"]["display_divisor"] == 100
    assert outcomes["Target signed fills"]["value"] is None
