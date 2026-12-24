from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from playwright.sync_api import expect

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from tests.market.test_customer_demand import config as demand_config
from tests.market.test_portfolio_integration import config as portfolio_config
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


@pytest.mark.parametrize("mode", ["private", "portfolio", "demand"])
def test_real_run_summary_only_shows_applicable_tiles(browser_app, explorer_store, mode):
    page, _, errors = browser_app
    login(page)
    cfg = (portfolio_config() if mode == "portfolio" else demand_config(2) if mode == "demand"
           else load_config(Path("tests/market/fixtures/efficiency_two_agents.yaml")))
    with ThreadPoolExecutor(max_workers=1) as pool:
        run = pool.submit(EngineRuns(explorer_store).execute, cfg).result(timeout=90)
    assert run["status"] == "completed"
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    tiles = page.locator("#run-overview > .run-outcomes")
    expect(tiles.get_by_role("heading", name="Traded volume", exact=True)).to_be_visible()
    headings = tiles.locator("h3").all_text_contents()
    assert ("Valuation period" in headings) == (mode == "portfolio")
    assert ("Customer orders received" in headings) == (mode == "demand")
    assert ("Cumulative buyer surplus" in headings) == (mode == "private")
    assert ("Allocative efficiency" in headings) == (mode != "demand")
    if mode == "demand":
        # The question-first overview keeps secondary metrics behind progressive disclosure.
        expect(tiles.get_by_role("heading", name="Mean time to fulfillment", exact=True)).not_to_be_visible()
        tiles.locator(".answer-additional > summary").click()
        missing = tiles.locator(".run-outcome").filter(has=page.get_by_role("heading", name="Mean time to fulfillment", exact=True))
        expect(missing).to_contain_text("No final measurement was recorded")
    else:
        expect(tiles).not_to_contain_text("Unavailable")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors
