from pathlib import Path

import yaml
from playwright.sync_api import expect

from quorum.config_cli import ExperimentConfig
from quorum.core.config import load_config
from quorum.core.experiments import ArmSpec
from quorum.packs.market.plugin import MarketPlugin
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.services.navigation import hierarchy
from quorum.services.story import StoryRequest, StoryService
from quorum.storage.queries import DiscoveryQuery, ViewRequest
from tests.market.test_efficiency_outputs import EXAMPLE
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store


def test_ten_run_example_enables_private_value_benchmark():
    path = Path("configs/market/market_scale_10x100_experiment.yaml")
    experiment = ExperimentConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    config = load_config(path.parent / experiment.base_config)
    assert len(experiment.seeds) == 10 and len(config.actors) == 10
    assert config.engine.end_time_us // config.engine.decision_interval_us == 100
    assert config.scenario_params["private_value_randomization"]["enabled"]
    assert not MarketPlugin().metric_unavailability(config.model_dump())
    MarketPlugin().validate(config)


def test_multi_run_efficiency_summaries_and_series(explorer_store):
    manifest = EngineExperiments(explorer_store).execute(load_config(EXAMPLE), [42, 43], arms=[ArmSpec(arm_id="baseline")])
    explorer = ExplorerService(explorer_store)
    ids = [run["run_id"] for run in manifest["runs"]]
    view = explorer.capture(ViewRequest(run_ids=ids))
    summary = StoryService(explorer).summary(StoryRequest(run_ids=ids, view=view))["data"]
    for run in summary["runs"]:
        outcome = next(o for o in summary["outcomes"][run["id"]] if o["key"] == "allocative_efficiency_percent")
        assert outcome["value"] is not None
        series = InspectionService(explorer).series(run["id"], view, "market.allocative_efficiency_percent")["data"]
        assert series["points"][-1]["value"] == outcome["value"]
    rows = hierarchy(explorer, summary["runs"][0]["experiment_id"])["data"]["runs"]
    assert len(rows) == 2 and all(r["summary_metrics"] and not r["metric_unavailability"] for r in rows)


def test_legacy_market_charts_hide_unconfigured_outcomes(browser_app, explorer_store):
    page, _, errors = browser_app
    config = load_config(Path("configs/market/market_first_trade.yaml"))
    result = EngineRuns(explorer_store).execute(config)
    explorer = ExplorerService(explorer_store)
    listed = explorer.discover(DiscoveryQuery())["data"]
    run = next(r for r in listed if r["id"] == result["run_id"])
    reason = run["metric_unavailability"]["allocative_efficiency_percent"]
    assert "no private-value schedules" in reason
    assert hierarchy(explorer, run["experiment_id"])["data"]["runs"][0]["metric_unavailability"] == run["metric_unavailability"]
    page.get_by_label("Explorer access token").fill(TOKEN)
    page.get_by_role("button", name="Connect to workspace").click()
    assert run["headline_metric"] is None
    page.get_by_role("button", name="All runs", exact=True).click()
    expect(page.locator("#runs tr")).to_have_count(3)
    expect(page.locator("#runs .run-efficiency")).to_have_count(0)
    page.evaluate("id => window.quorum.openRun(id)", result["run_id"])
    expect(page.locator("#run-overview")).to_be_visible()
    expect(page.locator("#run-overview > .run-outcomes")).not_to_contain_text("Allocative efficiency")
    page.get_by_role("button", name="Charts", exact=True).click()
    page.get_by_role("button", name="Show recorded charts", exact=True).click()
    for key in ("market.price:ACME", "market.volume:ACME"):
        page.get_by_label("Chart series", exact=True).select_option(key)
        expect(page.locator(".chart-box").filter(has=page.get_by_label("Chart series", exact=True)).locator("svg")).to_be_visible()
    assert errors == []
