from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from playwright.sync_api import expect

from quorum.core.experiments import ArmSpec
from quorum.packs.market.config import MarketModelConfig
from quorum.services.engine_experiments import EngineExperiments
from quorum.services.explorer import ExplorerService
from quorum.services.inspection import InspectionService
from quorum.storage import StorageConfig, create_backend
from quorum.storage.queries import ViewRequest
from tests.market.test_portfolio_integration import TradingAdapter, config
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


@pytest.fixture
def trading_models(monkeypatch):
    monkeypatch.setattr(MarketModelConfig, "adapter", lambda self: TradingAdapter())


def test_experiment_and_run_metrics_are_recorded_and_mapped(tmp_path, trading_models):
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        result = EngineExperiments(store).execute(config(), [0, 1], arms=[ArmSpec(arm_id="portfolio")])
        assert result["status"] == "completed"
        explorer = ExplorerService(store)
        inspector = InspectionService(explorer)
        for run in result["runs"]:
            run_id = run["run_id"]
            view = explorer.capture(ViewRequest(run_ids=[run_id]))
            metrics = inspector.rows("metrics", run_id, view)
            final = next(m for m in metrics if m["metric_key"] == "allocative_efficiency_percent")
            assert final["value_json"] == 81.25
            series = inspector.round_series(run_id, view)
            assert series["market.allocative_efficiency_percent"]["points"][-1]["value"] == 81.25
            assert series["market.period_allocative_efficiency_percent"]["points"][-1]["value"] == 80
            assert "market.remaining_gains_minor" in series and "market.interval_volume:X" in series
            descriptions = inspector.descriptors(run_id, view)["data"]
            assert "market.allocative_efficiency_percent" in descriptions["featured_series"]


def test_browser_graphs_efficiency_per_run_and_across_experiment(browser_app, explorer_store, trading_models):
    page, _, errors = browser_app
    login(page)
    # The synchronous browser fixture owns an asyncio loop. Run the actual
    # offline simulation on a separate thread, as the web worker does, rather
    # than silently inducing model runtime errors inside Playwright's loop.
    with ThreadPoolExecutor(max_workers=1) as executor:
        result = executor.submit(EngineExperiments(explorer_store).execute, config(), [0, 1],
                                 arms=[ArmSpec(arm_id="portfolio")]).result()
    assert result["status"] == "completed"
    inspector = InspectionService(ExplorerService(explorer_store))
    for recorded in result["runs"]:
        run_id = recorded["run_id"]
        view = inspector.explorer.capture(ViewRequest(run_ids=[run_id]))
        assert next(m for m in inspector.rows("metrics", run_id, view)
                    if m["metric_key"] == "allocative_efficiency_percent")["value_json"] == 81.25
    page.evaluate("id => window.quorum.openRun(id)", result["runs"][0]["run_id"])
    page.get_by_role("button", name="Charts", exact=True).click()
    charts = page.locator(".run-charts")
    charts.get_by_role("button", name="Show recorded charts").click()
    choices = charts.get_by_label("Chart series", exact=True)
    choices.select_option("market.allocative_efficiency_percent")
    expect(charts.locator("svg").first).to_be_visible()
    expect(charts).to_contain_text("Allocative efficiency")
    screenshots = Path('data/portfolio-chart-browser')
    screenshots.mkdir(parents=True,exist_ok=True)
    page.screenshot(path=str(screenshots/'run.png'),full_page=True)
    choices.select_option("market.period_allocative_efficiency_percent")
    expect(charts).to_contain_text("current period")
    page.evaluate("id => {location.hash=encodeURIComponent(JSON.stringify({experiment:id,screen:'experiment'}));}", result["experiment_id"])
    page.reload()
    choice = page.get_by_label("Experiment metric", exact=True)
    expect(choice).to_be_enabled()
    choice.select_option("allocative_efficiency_percent")
    expect(page.locator(".experiment-chart-plot svg")).to_have_count(1)
    expect(page.locator(".run-legend strong")).to_have_text("Runs · 2 of 2 shown")
    assert page.locator(".experiment-chart-plot [data-run-id]").evaluate_all("nodes => new Set(nodes.map(n=>n.dataset.runId)).size") == 2
    expect(page.get_by_text('Loading experiment explanation…',exact=True)).to_have_count(0)
    page.screenshot(path=str(screenshots/'experiment.png'),full_page=True)
    choice.select_option("market.remaining_gains_minor")
    expect(page.locator(".experiment-chart-plot svg")).to_have_count(1)
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert errors == []


def test_real_ray_transfers_portfolio_metrics_and_news(tmp_path):
    pytest.importorskip("ray")
    from quorum.services.execution import ExecutionConfig
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as store:
        result = EngineExperiments(store).execute(config(), [7],
            ExecutionConfig(backend="ray", max_parallel_runs=1), arms=[ArmSpec(arm_id="portfolio")])
        assert result["status"] == "completed"
        explorer = ExplorerService(store)
        inspector = InspectionService(explorer)
        run_id = result["runs"][0]["run_id"]
        view = explorer.capture(ViewRequest(run_ids=[run_id]))
        metrics = inspector.rows("metrics", run_id, view)
        assert next(m for m in metrics if m["metric_key"] == "allocative_efficiency_percent")["value_json"] == 0
        assert inspector.round_series(run_id, view)["market.valuation_period"]["points"][-1]["value"] == 1
        assert any(e["type"] == "market.news_published" for e in inspector.rows("events", run_id, view))
