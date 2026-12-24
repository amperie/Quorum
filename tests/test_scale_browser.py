from playwright.sync_api import expect

from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_overview_zoom_cohort_search_and_time_precision(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.evaluate("id => window.quorum.openRun(id)", manifest["runs"][0]["run_id"])
    expect(page.locator('.range-scope')).to_contain_text('Full run')
    page.get_by_label('Timeline axis', exact=True).select_option('time')
    expect(page.locator(".overview-bins button")).to_have_count(31)
    assert page.evaluate("window.quorum.seconds(5234567)") == "5.2 seconds"
    assert page.evaluate("window.quorum.seconds(5250000)") == "5.3 seconds"
    page.get_by_label("Search agents", exact=True).fill("A")
    expect(page.locator(".scale-overview table")).to_contain_text("A")
    page.locator(".participant-filters").evaluate("e=>e.open=true")
    page.get_by_label("Selected agent", exact=True).select_option("A")
    page.wait_for_function("() => window.quorum.state.page.overview.participant === 'A'")
    expect(page.get_by_label("Selected agent", exact=True)).to_have_value("A")
    page.locator(".overview-bins button").first.click()
    expect(page.get_by_label("Overview through · seconds", exact=True)).to_have_value("0")
    page.get_by_role("button", name="Full run", exact=True).click()
    expect(page.locator(".range-scope")).to_contain_text("Full run")
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    expect(page.get_by_label("Selected agent", exact=True)).to_have_value("A")
    page.reload()
    expect(page.get_by_label("Selected agent", exact=True)).to_have_value("A")
    assert errors == []


def test_experiment_overview_and_mobile_layout(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.locator("#runs button[data-experiment-id]").first.click()
    expect(page.get_by_role("heading", name="Across all recorded repetitions")).to_be_visible()
    expect(page.locator("#story")).to_contain_text("2 runs · 1 seeds · 2 arms")
    outcome = page.get_by_label("Compare outcome", exact=True)
    expect(outcome).to_be_visible()
    expect(page.get_by_label("Episode for explanation")).to_be_hidden()
    page.evaluate("id => window.quorum.openRun(id)", manifest["runs"][0]["run_id"])
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    expect(page.locator(".range-scope")).to_be_visible()
    assert errors == []


def test_empty_range_preserves_selected_symbol(browser_app, explorer_store):
    from pathlib import Path

    from quorum.core.config import load_config
    from quorum.services.engine_runs import EngineRuns

    page, _, errors = browser_app
    login(page)
    run = EngineRuns(explorer_store).execute(load_config(Path("configs/market/market_first_trade.yaml")))
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    symbol = page.get_by_label("Trading symbol", exact=True)
    expect(symbol.locator("option[value=ACME]")).to_have_count(1)
    page.locator(".participant-filters").evaluate("el => el.open = true")
    symbol.select_option("ACME")
    page.get_by_label("Timeline axis", exact=True).select_option("time")
    page.get_by_label("Overview from · seconds", exact=True).fill("60")
    page.get_by_label("Overview through · seconds", exact=True).fill("70")
    page.get_by_role("button", name="Apply overview range", exact=True).click()
    expect(page.locator(".shared-filters")).to_contain_text("0 events")
    expect(symbol).to_have_value("ACME")
    expect(page.get_by_label("Overview from · seconds", exact=True)).to_have_value("60")
    page.reload()
    expect(page.locator(".shared-filters")).to_contain_text("0 events")
    expect(page.get_by_label("Trading symbol", exact=True)).to_have_value("ACME")
    assert errors == []
