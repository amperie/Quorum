from playwright.sync_api import expect

from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_large_study_navigation_keeps_run_details_accessible(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.route('**/experiments/*/navigation', lambda route: route.fulfill(
        status=400, content_type='application/json',
        body='{"error":{"message":"Hierarchy is limited to 1000 runs"}}'))
    page.evaluate('id=>window.quorum.openRun(id)', manifest['runs'][0]['run_id'])
    expect(page.locator('#detail')).to_be_visible()
    expect(page.locator('.run-switcher')).to_contain_text('use All runs and filters')
    assert errors == []


def test_hierarchy_size_error_replaces_loading_message(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.route('**/experiments/*/navigation', lambda route: route.fulfill(
        status=400, content_type='application/json',
        body='{"error":{"message":"Hierarchy is limited to 1000 runs; use All runs and filters"}}'))
    page.evaluate('id=>window.openExperiment(id)', manifest['experiment_id'])
    page.get_by_role('button', name='Conditions', exact=True).click()
    expect(page.get_by_role('alert')).to_contain_text('use All runs and filters')
    assert errors == []
