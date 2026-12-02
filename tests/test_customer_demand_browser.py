from playwright.sync_api import expect

from quorum.services.engine_runs import EngineRuns
from tests.market.test_customer_demand import config
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_customer_demand_inventory_history_in_browser(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = EngineRuns(explorer_store).execute(config())
    assert run["status"] == "completed"
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Agent inventories", exact=True).click()
    panel = page.locator(".agent-state")
    page.get_by_label("Inventory agent", exact=True).select_option("trader_1")
    expect(panel).to_contain_text("Available cash")
    expect(panel).to_contain_text("Outstanding customer demand")
    expect(panel).to_contain_text("ENERGY")
    page.get_by_label("Inventory history metric").select_option(label="ENERGY · Outstanding customer demand")
    expect(panel.locator("svg circle").first).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert errors == []
