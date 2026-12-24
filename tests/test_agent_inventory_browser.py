from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.test_activity_browser import learning_run
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as base_store  # noqa: F401


@pytest.fixture
def explorer_store(base_store):  # noqa: F811
    base_store.config.query.max_artifact_bytes = 1024
    return base_store


def test_overall_inventory_charts_overlay_agents(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Charts", exact=True).click()
    charts = page.locator(".run-charts")
    charts.get_by_role("button", name="Show recorded charts").click()
    charts.get_by_role("button", name="Load agent state charts", exact=True).click()
    series = charts.get_by_label("Chart series", exact=True)
    series.select_option(label="Agent inventories · Available cash · Researcher snapshots")
    expect(charts.locator('polyline[data-agent="seller"]')).to_have_count(1)
    expect(charts.locator('polyline[data-agent="ai_buyer"]')).to_have_count(1)
    assert "$400.00 USD" in charts.locator('circle[data-agent="seller"]').last.get_attribute("aria-label")
    charts.get_by_role("checkbox", name="seller (seller)", exact=True).uncheck()
    expect(charts.locator('polyline[data-agent="seller"]')).to_have_count(0)
    series.select_option(label="Agent inventories · ACME · Available shares · Researcher snapshots")
    expect(charts.locator('polyline[data-agent="ai_buyer"]')).to_have_count(1)
    expect(charts.get_by_role("checkbox", name="seller (seller)", exact=True)).not_to_be_checked()
    series.select_option(label="Agent inventories · Available cash · Agent observations")
    expect(charts).to_contain_text("Recorded agent inputs")
    dot = charts.locator('circle[data-agent="ai_buyer"]').last
    dot.focus()
    dot.press("Enter")
    expect(charts.locator(".metric-explanation").first).to_contain_text("Available cash")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert errors == []


def test_inventory_history_and_timeline_navigation(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Agent inventories", exact=True).click()
    panel = page.locator(".agent-state")
    expect(panel).to_contain_text("information spaces")
    page.get_by_label("Inventory agent", exact=True).select_option("ai_buyer")
    expect(panel).to_contain_text("Available cash")
    expect(panel).to_contain_text("ACME · Settled shares")
    page.get_by_label("Inventory history metric").select_option(label="ACME · Settled shares")
    panel.locator("svg circle").last.focus()
    panel.locator("svg circle").last.press("Enter")
    expect(panel.get_by_role("button", name="Next observation")).to_be_disabled()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    panel.screenshot(path="data/ui-evidence/agent-inventory-mobile.png")
    page.get_by_label("Inventory evidence source").select_option("researcher")
    page.get_by_label("Inventory agent", exact=True).select_option("seller")
    panel.get_by_role("button", name="Next observation").click()
    expect(panel).to_contain_text("$400.00 USD")
    expect(panel).to_contain_text("Researcher-only world snapshots")
    page.get_by_label("Inventory evidence source").select_option("agent")
    page.get_by_label("Inventory agent", exact=True).select_option("ai_buyer")
    panel.get_by_role("button", name="Open this decision in timeline").click()
    expect(page.get_by_role("complementary", name="Interaction detail")).to_be_visible()
    assert errors == []
