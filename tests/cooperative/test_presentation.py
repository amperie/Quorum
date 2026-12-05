import json
from pathlib import Path

from quorum.core.config import load_config
from quorum.packs.cooperative.plugin import CooperativePlugin
from quorum.services.presentation import event_summary


def test_presentations_use_recorded_evidence():
    cfg = load_config(Path("configs/cooperative.yaml"))
    plugin = CooperativePlugin()
    run = plugin.build(cfg)
    run.run()
    artifacts = plugin.artifacts(run)
    assert json.loads(artifacts["cooperative.json"])["outcome"] == "successful"
    assert "Rejected: deadline:" in artifacts["cooperative.html"]
    assert "Feasible" in artifacts["cooperative.html"]
    assert "Not selected for independent evaluation" in artifacts["cooperative.html"]
    assert plugin.presentation().headline_metric == "time_to_solution_us"
    facts = plugin.state_facts(run.registry.codec.encode(run.snapshot()), cfg.model_dump())
    assert any(f.key == "outcome" and f.value == "successful" for f in facts)
    for event in run.events:
        if event.kind == "cooperative.progress":
            summary = event_summary({"type": event.kind, "payload_json": {
                "engine_event": run.registry.codec.encode(event)}}, cfg.model_dump())
            assert summary["title"] == "Workflow progress"


def test_report_in_browser(tmp_path):
    from playwright.sync_api import sync_playwright

    plugin = CooperativePlugin()
    run = plugin.build(load_config(Path("configs/cooperative.yaml")))
    run.run()
    report = tmp_path / "cooperative.html"
    report.write_text(plugin.artifacts(run)["cooperative.html"], encoding="utf-8")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(report.as_uri())
        assert page.locator("section").count() == 6
        assert page.locator('[aria-label="Schedule timeline"]').count() == 6
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
        browser.close()
