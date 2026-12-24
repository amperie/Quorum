from pathlib import Path

from playwright.sync_api import expect

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_shared_scope_tabs_outcomes_and_zoom(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = EngineRuns(explorer_store).execute(load_config(Path("configs/market/market_first_trade.yaml")))
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    scope = page.locator(".shared-filters")
    expect(scope.locator(".range-scope")).to_contain_text("Full run")
    for label in ("Overview", "Timeline & decisions", "Agents & spaces", "Charts", "Outcomes", "Technical evidence"):
        expect(page.locator("#run-tabs").get_by_role("button", name=label, exact=True)).to_be_visible()
    expect(page.locator(".scale-overview table")).to_contain_text("Trade")
    page.get_by_label("Timeline axis", exact=True).select_option("time")
    page.get_by_label("Overview from · seconds", exact=True).fill("3")
    page.get_by_label("Overview through · seconds", exact=True).fill("4")
    page.get_by_role("button", name="Apply overview range", exact=True).click()
    expect(scope.locator(".range-scope")).to_contain_text("Selected window")
    page.get_by_role("button", name="Outcomes", exact=True).click()
    expect(page.locator(".run-results")).to_contain_text("Full-run outcomes")
    expect(page.locator(".run-results")).to_contain_text("Trading activity")
    expect(page.locator(".run-results")).to_contain_text("Volume (shares)")
    expect(scope).not_to_be_visible()
    page.get_by_role("button", name="Charts", exact=True).click()
    expect(scope).to_be_visible()
    page.get_by_role("button", name="Show recorded charts", exact=True).click()
    page.get_by_label("Chart series", exact=True).select_option(index=1)
    expect(page.locator(".run-charts svg")).to_be_visible()
    expect(page.get_by_label("Chart from · seconds", exact=True)).to_have_value("3")
    page.get_by_role("button", name="Previous range", exact=True).click()
    expect(scope.locator(".range-scope")).to_contain_text("Full run")
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.locator(".category-bubbles button").filter(has_text="Trade").click()
    expect(page.locator(".run-activity .activity-card")).to_have_count(1)
    page.locator(".run-activity .activity-card > button").first.click()
    expect(page.locator(".run-activity .activity-panel")).to_be_visible()
    page.get_by_role("button", name="Technical evidence", exact=True).click()
    expect(page.locator("#run-technical")).to_be_visible()
    expect(page.locator("#run-provenance")).to_contain_text("Run ID, configuration and provenance")
    expect(scope).not_to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.locator("#detail").screenshot(path="data/ui-evidence/usability-mobile.png")
    assert errors == []


def test_generic_pack_empty_outcomes_and_range_persistence(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.evaluate("id => window.quorum.openRun(id)", manifest["runs"][0]["run_id"])
    page.locator(".overview-bins button").first.click()
    expect(page.locator(".range-scope")).to_contain_text("Selected window")
    page.get_by_role("button", name="Zoom out", exact=True).click()
    expect(page.get_by_label("Overview through · round", exact=True)).not_to_have_value("0")
    page.get_by_role("button", name="Outcomes", exact=True).click()
    expect(page.locator(".extra-run-pane:visible")).to_contain_text("Results unavailable")
    expect(page.locator(".shared-filters")).not_to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="Outcomes", exact=True)).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Overview", exact=True).click()
    expect(page.locator(".range-scope")).to_contain_text("Selected window")
    page.get_by_role("button", name="Full run", exact=True).click()
    expect(page.locator(".range-scope")).to_contain_text("Full run")
    assert errors == []


def test_invalid_range_during_pending_filter_does_not_lock_views(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.evaluate("id => window.quorum.openRun(id)", manifest["runs"][0]["run_id"])
    expect(page.get_by_role("button", name="Details for A", exact=True)).to_be_visible()
    page.get_by_label("Timeline axis", exact=True).select_option("time")
    expect(page.get_by_label("Overview from · seconds", exact=True)).to_be_enabled()
    pending = []
    page.route("**/run-overview", lambda route: pending.append(route))
    page.get_by_role("button", name="Apply overview range", exact=True).click()
    expect(page.locator(".scale-overview")).to_have_attribute("aria-busy", "true")
    expect(page.get_by_label("Overview from · seconds", exact=True)).to_be_disabled()
    expect(page.get_by_label("Overview through · seconds", exact=True)).to_be_disabled()
    expect(page.get_by_role("button", name="Apply overview range", exact=True)).to_be_disabled()
    assert len(pending) == 1
    pending[0].continue_()
    expect(page.locator(".scale-overview")).to_have_attribute("aria-busy", "false")
    page.get_by_label("Overview from · seconds", exact=True).fill("2")
    page.get_by_label("Overview through · seconds", exact=True).fill("1")
    page.get_by_role("button", name="Apply overview range", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("Overview end must follow start")
    assert len(pending) == 1
    page.get_by_role("button", name="Details for A", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    assert errors == []


def test_timeline_details_stay_below_tabs_while_scrolling(browser_app):
    page, manifest, errors = browser_app
    login(page)
    page.set_viewport_size({"width": 1440, "height": 800})
    page.evaluate("id => window.quorum.openRun(id)", manifest["runs"][0]["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.locator(".run-activity .activity-card > button").first.click()
    panel = page.locator(".run-activity .activity-panel")
    expect(panel).to_be_visible()
    page.evaluate("window.scrollBy(0, 600)")
    page.wait_for_function("""() => {
      const panel = document.querySelector('.run-activity .activity-panel').getBoundingClientRect();
      const tabs = document.querySelector('#run-tabs').getBoundingClientRect();
      return panel.top >= tabs.bottom && panel.bottom <= innerHeight;
    }""")
    assert panel.evaluate("el => getComputedStyle(el).position") == "sticky"
    page.set_viewport_size({"width": 390, "height": 844})
    assert panel.evaluate("el => getComputedStyle(el).position") == "static"
    assert errors == []
