from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect

from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_chart_displays_first_run_before_slow_run_and_keeps_failure_visible(browser_app):
    page, manifest, errors = browser_app
    login(page)
    held = []
    slow_id = manifest["runs"][1]["run_id"]
    def route(request):
        query = parse_qs(urlparse(request.request.url).query)
        if query.get("run_id") == [slow_id]:
            held.append(request)
        else:
            request.continue_()
    page.route("**/charts?*", route)
    page.evaluate("id => {location.hash=encodeURIComponent(JSON.stringify({experiment:id,screen:'experiment'}));}", manifest["experiment_id"])
    expect(page.locator(".experiment-chart-toolbar")).to_contain_text("1/2 loaded")
    expect(page.locator('svg[aria-label^="Experiment "]')).to_have_count(1)
    assert len(held) == 1
    held[0].fulfill(status=503, content_type="application/json", body='{"error":{"message":"Storage unavailable"}}')
    expect(page.locator(".experiment-chart-toolbar")).to_contain_text("Could not load all charts (1/2 loaded)")
    page.get_by_role("button", name="Hide all", exact=True).click()
    expect(page.locator(".experiment-chart-toolbar")).to_contain_text("Storage unavailable")
    assert errors == []
