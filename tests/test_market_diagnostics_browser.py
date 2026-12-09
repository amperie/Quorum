from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from playwright.sync_api import expect

from quorum.core.experiments import ArmSpec
from quorum.packs.market.config import MarketModelConfig
from quorum.services.engine_experiments import EngineExperiments
from tests.market.test_portfolio_integration import TradingAdapter, config
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_agent_metric_comparison_and_filters(browser_app, explorer_store, monkeypatch):
    page, _, errors = browser_app
    login(page)
    monkeypatch.setattr(MarketModelConfig, 'adapter', lambda self: TradingAdapter())
    # Playwright owns an event loop on this thread; agent runtimes own theirs.
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(EngineExperiments(explorer_store).execute,
                             config(), [0], arms=[ArmSpec(arm_id='portfolio')]).result()
    assert result['status'] == 'completed'
    page.evaluate('id=>window.quorum.openRun(id)', result['runs'][0]['run_id'])
    page.get_by_role('button', name='Charts', exact=True).click()
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    select = page.get_by_label('Chart series', exact=True)
    select.select_option('agents:market.agent.economic_gain')
    chart = page.locator('svg[aria-label^="agents:market.agent.economic_gain"]')
    expect(chart.locator('polyline[data-agent]')).to_have_count(2)
    assert len(set(chart.locator('circle').evaluate_all('nodes=>nodes.map(n=>n.getAttribute("cy"))'))) > 1
    expect(page.get_by_label('Show agent A', exact=True)).to_be_checked()
    page.get_by_label('Show agent A', exact=True).uncheck()
    expect(chart.locator('polyline[data-agent="A"]')).to_have_count(0)
    expect(chart.locator('polyline[data-agent="B"]')).to_have_count(1)
    page.get_by_role('button', name='Hide all agents', exact=True).click()
    expect(page.get_by_text('No agents selected. Select an agent or show all agents.')).to_be_visible()
    page.get_by_role('button', name='Show all agents', exact=True).click()
    expect(chart.locator('polyline[data-agent]')).to_have_count(2)
    screenshots = Path('data/agent-metric-browser')
    screenshots.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(screenshots/'desktop.png'), full_page=True)
    select.select_option('agents:market.agent.harmful_losses')
    expect(page.locator('svg[aria-label^="agents:market.agent.harmful_losses"] polyline')).to_have_count(2)
    select.select_option('agents:market.agent.allocation_gap')
    expect(page.locator('svg[aria-label^="agents:market.agent.allocation_gap"] polyline')).to_have_count(2)
    select.select_option('agents:market.executed_quantity')
    expect(page.locator('svg[aria-label^="agents:market.executed_quantity"] polyline')).to_have_count(2)
    page.set_viewport_size({'width':390, 'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    page.screenshot(path=str(screenshots/'mobile.png'), full_page=True)
    page.set_viewport_size({'width':1440, 'height':1100})
    select.select_option('agents:market.agent.economic_gain')
    expect(chart.locator('polyline[data-agent]')).to_have_count(2)
    chart.locator('circle').last.click()
    expect(page.locator('.chart-box').first).to_contain_text('recorded End of round 6: 7,000 currency minor units')
    assert not errors


def test_diagnostic_drilldown_and_experiment(browser_app,explorer_store,monkeypatch):
    page,_,errors = browser_app
    login(page)
    monkeypatch.setattr(MarketModelConfig,"adapter",lambda self:TradingAdapter())
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(EngineExperiments(explorer_store).execute,
                             config(), [0,1], arms=[ArmSpec(arm_id="portfolio")]).result()
    assert result["status"] == "completed"
    requests = []
    page.on("request",lambda req: requests.append(req.url))
    page.evaluate("id=>window.quorum.openRun(id)",result["runs"][0]["run_id"])
    page.get_by_role("button",name="Diagnostics",exact=True).click()
    root = page.locator(".market-diagnostics").first
    expect(root).to_contain_text("81.25%",timeout=30000)
    expect(root).to_contain_text("Recorded through End of round 6")
    expect(root.locator(".time-binned button")).to_have_count(10)
    root.get_by_role("button",name="X · Period 2",exact=False).click()
    expect(root.get_by_role("heading",name="X · Period 2 allocation gap")).to_be_visible()
    expect(root).to_contain_text("Actual shares")
    root.get_by_label("Diagnostic type",exact=True).select_option("execution")
    root.get_by_role("button",name="Inspect evidence 1",exact=True).click()
    expect(root.get_by_label("Diagnostic evidence detail")).to_contain_text("private gain minor")
    with page.expect_download() as exchange_download:
        root.get_by_role("button",name="Download original exchange event").click()
    assert exchange_download.value.suggested_filename == "recorded-exchange-event.json"
    root.get_by_role("button",name="Clear stock and period",exact=True).click()
    root.get_by_label("Diagnostic type",exact=True).select_option("news_observed")
    expect(root).to_contain_text("news observed")
    root.get_by_role("button",name="Inspect evidence 1",exact=True).click()
    expect(root.get_by_label("Diagnostic evidence detail")).to_contain_text("delivered at us")
    with page.expect_download() as download:
        root.get_by_role("button",name="Download original observation and model response").click()
    assert download.value.suggested_filename == "recorded-model-evidence.json"
    screenshots = Path("data/diagnostic-browser")
    screenshots.mkdir(parents=True,exist_ok=True)
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=str(screenshots/"desktop.png"),full_page=True)
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=str(screenshots/"mobile.png"),full_page=True)
    page.reload()
    expect(page.get_by_role("button",name="Diagnostics",exact=True)).to_have_attribute("aria-pressed","true")
    page.set_viewport_size({"width":1440,"height":1100})
    page.evaluate("id=>{location.hash=encodeURIComponent(JSON.stringify({experiment:id,screen:'experiment'}));}",result["experiment_id"])
    page.reload()
    page.get_by_role("button",name="Show experiment diagnostics",exact=True).click()
    expect(page.locator(".market-diagnostics").first).to_contain_text("Ready: 2 of 2",timeout=30000)
    expect(page.locator(".market-diagnostics").first).to_contain_text("81.25%")
    page.locator(".market-diagnostics").first.get_by_role("button",name="X · Period 1",exact=False).click()
    expect(page.locator(".market-diagnostics").first).to_contain_text("First 90% capture (seconds)")
    page.screenshot(path=str(screenshots/"experiment.png"),full_page=True)
    assert sum("/diagnostics?" in url for url in requests) < 20
    assert not errors
