from pathlib import Path

import pytest
from playwright.sync_api import expect

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as base_store  # noqa: F401


@pytest.fixture
def explorer_store(base_store):  # noqa: F811
    base_store.config.query.max_artifact_bytes = 1024
    return base_store


def test_price_chart_reads_source_over_general_artifact_limit(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = EngineRuns(explorer_store).execute(load_config(Path('configs/market/market_first_trade.yaml')))
    page.evaluate('id => window.quorum.openRun(id)', run['run_id'])
    expect(page.locator('.category-bubbles button').first).to_be_visible(timeout=20000)
    page.get_by_role('button', name='Charts', exact=True).click()
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    choices = page.get_by_label('Chart series', exact=True)
    expect(choices).to_be_visible()
    price = choices.locator('option').evaluate_all("options => options.find(o => o.value.startsWith('market.price:')).value")
    choices.select_option(price)
    expect(page.locator('.run-charts svg')).to_be_visible(timeout=20000)
    choices.select_option(price.replace('market.price:', 'market.volume:'))
    expect(page.locator('.run-charts svg')).to_be_visible()
    choices.select_option(price)
    expect(page.locator('.run-charts svg')).to_be_visible()
    assert errors == []
