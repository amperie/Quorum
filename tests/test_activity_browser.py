from pathlib import Path

from playwright.sync_api import expect

from quorum.core.config import RunConfig, load_config
from quorum.services.engine_runs import EngineRuns
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def learning_run(store):
    data = load_config(Path("configs/market/market_first_trade_ai.yaml")).model_dump()
    data["scenario_params"]["models"] = {"fake_response": '{"action":"buy","symbol":"ACME","quantity":1,"price":10000}'}
    return EngineRuns(store).execute(RunConfig.model_validate(data))


def test_vertical_timeline_groups_trade_and_drills_into_model(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    feed = page.locator(".activity-feed")
    expect(feed).to_be_visible()
    page.get_by_role("button", name="Load more activity").click()
    trade = feed.get_by_role("button", name="ai_buyer bought 1 ACME", exact=False)
    expect(trade).to_be_visible()
    expect(trade.locator("..")).to_contain_text("2 linked records")
    trade.click()
    panel = page.get_by_role("complementary", name="Interaction detail")
    expect(panel).to_contain_text("$100.00 USD")
    expect(panel.get_by_text("Action accepted", exact=True)).to_be_visible()
    panel.get_by_role("button", name="What ai_buyer knew").click()
    expect(panel).to_contain_text("best ask $100.00 USD")
    panel.get_by_role("button", name="Previous recorded decision").click()
    expect(panel).to_contain_text("Recorded model decisions")
    expect(panel).to_contain_text("Model returned buy")
    panel.get_by_text("Instruction and observations sent to the model", exact=True).click()
    expect(panel).to_contain_text("Buy exactly one ACME share")
    panel.get_by_role("button", name="Close detail").click()
    expect(panel).to_be_hidden()
    expect(trade).to_be_focused()
    page.get_by_label("Participant activity", exact=True).select_option("ai_buyer")
    expect(feed.get_by_role("button", name="3 s buyer bought 3 ACME", exact=False)).to_have_count(0)
    page.get_by_label("Participant activity", exact=True).select_option("")
    expect(page.locator(".state-changes")).to_contain_text("$400.00 USD")
    page.get_by_label("State participant", exact=True).select_option("ai_buyer")
    expect(page.locator(".state-changes tbody")).to_contain_text("$200.00 USD")
    expect(page.locator(".state-changes tbody")).to_contain_text("$100.00 USD")
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path="data/ui-evidence/vertical-learning-mobile.png", full_page=True)
    assert errors == []


def test_vertical_timeline_append_and_time_filter(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    first = page.locator(".activity-feed .activity-card").first
    initial = first.text_content()
    more = page.get_by_role("button", name="Load more activity")
    if more.is_visible():
        # Unapplied edits must not invalidate the cursor for the displayed range.
        page.get_by_label("From · seconds", exact=True).fill("99")
        more.click()
        expect(first).to_have_text(initial)
        expect(page.locator(".activity-feed")).to_contain_text("ai_buyer bought 1 ACME")
    page.get_by_label("Jump to · seconds", exact=True).fill("3")
    page.get_by_role("button", name="Jump to time", exact=True).click()
    expect(page.locator(".activity-feed time").first).to_have_text("3 s")
    page.get_by_label("From · seconds", exact=True).fill("5")
    page.get_by_label("Through · seconds", exact=True).fill("1")
    page.get_by_role("button", name="Apply time range").click()
    expect(page.locator("#notice")).to_contain_text("End time must follow")
    assert errors == []


def test_failed_range_and_agent_reads_can_retry(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    first = page.locator(".activity-feed .activity-card").first
    initial = first.text_content()
    page.route("**/timeline?**", lambda route: route.fulfill(status=500,
        content_type="application/json", body='{"error":{"message":"Temporary failure"}}'))
    page.get_by_label("From · seconds", exact=True).fill("3")
    page.get_by_role("button", name="Apply time range").click()
    expect(page.locator(".run-activity")).to_contain_text("Could not load activity")
    expect(first).to_have_text(initial)
    page.unroute("**/timeline?**")
    page.get_by_role("button", name="Apply time range").click()
    page.locator(".activity-feed").get_by_role("button", name="buyer bought 3 ACME", exact=False).click()
    panel = page.locator(".activity-panel")
    page.route("**/inspection", lambda route: route.fulfill(status=500,
        content_type="application/json", body='{"error":{"message":"Temporary failure"}}'))
    panel.get_by_role("button", name="What buyer knew", exact=True).click()
    expect(panel).to_contain_text("Could not load agent observations")
    page.unroute("**/inspection")
    panel.get_by_role("button", name="What buyer knew", exact=True).click()
    expect(panel).to_contain_text("What buyer observed")
    assert errors == []
