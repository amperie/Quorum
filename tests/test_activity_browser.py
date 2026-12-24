from pathlib import Path

from playwright.sync_api import expect

from quorum.core.config import RunConfig, load_config
from quorum.services.engine_runs import EngineRuns
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def learning_run(store):
    data = load_config(Path("configs/market/market_first_trade_ai.yaml")).model_dump()
    data["scenario_params"]["models"] = {"fake_response": '{"action":"buy","symbol":"ACME","quantity":1,"price":10000,"reasoning":"The available ask fits my cash limit and the task calls for one share."}'}
    return EngineRuns(store).execute(RunConfig.model_validate(data))


def test_round_metric_chart_shows_bands_and_opens_recorded_explanation(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_role("button", name="Charts", exact=True).click()
    charts = page.locator(".run-charts")
    charts.get_by_role("button", name="Show recorded charts").click()
    charts.get_by_label("Chart series", exact=True).select_option("market.information_age:ai_buyer")
    expect(charts.locator(".expected-band").first).to_be_visible()
    dot = charts.locator("svg circle[role=button]").last
    dot.focus()
    dot.press("Enter")
    expect(charts).to_contain_text("Measurement explanation")
    expect(charts).to_contain_text("Expected range:")
    expect(charts).to_contain_text("freshness benchmark, not a policy violation")
    expect(charts.get_by_label("Chart from · seconds", exact=True)).to_have_value("4")
    expect(charts.locator("svg circle[role=button]")).to_have_count(1)
    expect(charts).to_contain_text("Measurement explanation")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    charts.screenshot(path="data/ui-evidence/round-metric-mobile.png")
    charts.get_by_role("button", name="Open recorded round", exact=True).click()
    panel = page.locator(".activity-panel")
    expect(panel).to_contain_text("measurements")
    expect(panel).to_contain_text("Before this round's proposed actions execute")
    expect(panel.get_by_role("button", name="Recorded observations for ai_buyer", exact=True)).to_be_visible()
    assert errors == []


def test_custom_round_metrics_render_missing_and_outside_values(browser_app, explorer_store, monkeypatch):
    from quorum.packs.toy_transfer.plugin import ToyPlugin
    from tests.test_round_metrics import sample
    page, _, errors = browser_app
    login(page)
    monkeypatch.setattr(ToyPlugin, "round_metrics", lambda self, state, views, time, index, config:
                        (sample(value=None, missing_reason="No reading") if index == 1 else sample(value=index),))
    run = EngineRuns(explorer_store).execute(load_config(Path("configs/toy.yaml")))
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_role("button", name="Charts", exact=True).click()
    charts = page.locator(".run-charts")
    charts.get_by_role("button", name="Show recorded charts").click()
    charts.get_by_label("Chart series", exact=True).select_option("custom")
    expect(charts.get_by_role("button", name="Outside expected range", exact=False)).to_be_visible()
    charts.get_by_role("button", name="Missing measurement", exact=False).click()
    expect(charts.locator(".metric-explanation")).to_contain_text("Unavailable")
    expect(charts.locator(".metric-explanation")).to_contain_text("No reading")
    assert charts.locator("svg polyline").count() == 2
    assert errors == []


def test_vertical_timeline_groups_trade_and_drills_into_model(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    feed = page.locator(".activity-feed")
    expect(feed).to_be_visible()
    markers = page.get_by_role("region", name="Recorded world snapshots")
    expect(markers).to_contain_text("2 recorded world snapshots")
    expect(markers.get_by_role("button")).to_have_count(2)
    markers.get_by_role("button").last.click()
    expect(page.get_by_role("complementary", name="Interaction detail")).to_contain_text("State after the selected committed transition")
    page.locator(".category-bubbles button").filter(has_text="Trade").click()
    trade = feed.locator('.activity-card > button:not(.timeline-event-marker)').filter(has_text='ai_buyer bought 1 ACME')
    expect(trade).to_be_visible()
    trade.click()
    panel = page.get_by_role("complementary", name="Interaction detail")
    expect(panel).to_contain_text("$100.00 USD")
    expect(panel.get_by_text("Action accepted", exact=True)).to_be_visible()
    panel.get_by_role("button", name="Recorded observations for ai_buyer").click()
    panel.get_by_text("Show earlier recorded observations", exact=True).click()
    expect(panel).to_contain_text("best ask $100.00 USD")
    expect(panel.get_by_role("heading", name="Information access", exact=True)).to_be_visible()
    expect(panel.get_by_role("heading", name="Own orders in the recorded account snapshot", exact=True)).to_be_visible()
    panel.get_by_role("button", name="Recorded world snapshot", exact=True).click()
    expect(panel).to_contain_text("Exact state for this event is unavailable")
    expect(panel.get_by_text("seller · Cash", exact=False)).not_to_be_visible()
    panel.get_by_text("Show earlier snapshot (not state at this event)", exact=True).click()
    expect(panel).to_contain_text("Researcher-only snapshot recorded at")
    expect(panel).to_contain_text("seller · Cash")
    panel.get_by_role("button", name="Recorded information-space snapshot", exact=True).click()
    panel.get_by_text("Show earlier snapshot (not state at this event)", exact=True).click()
    expect(panel).to_contain_text("This run has no named information spaces configured")
    panel.get_by_role("button", name="Previous recorded decision").click()
    expect(panel).to_contain_text("Model call 1")
    expect(panel).to_contain_text("Model returned buy")
    expect(panel.locator('.event-model details[open]')).to_have_count(0)
    panel.get_by_text("Model response", exact=True).click()
    expect(panel.locator('.event-model')).to_contain_text('The available ask fits my cash limit and the task calls for one share.')
    panel.get_by_text("Model prompt", exact=True).click()
    expect(panel).to_contain_text("Buy exactly one ACME share")
    expect(panel).to_contain_text("Always include reasoning")
    panel.get_by_role("button", name="Close detail").click()
    expect(panel).to_be_hidden()
    expect(trade).to_be_focused()
    page.locator(".participant-filters").evaluate("e=>e.open=true")
    page.get_by_label("Selected agent", exact=True).select_option("ai_buyer")
    expect(feed.get_by_role("button", name="3.0 seconds buyer bought 3 ACME", exact=False)).to_have_count(0)
    page.locator(".participant-filters").evaluate("e=>e.open=true")
    page.get_by_label("Selected agent", exact=True).select_option("")
    expect(feed.locator('.activity-card > button:not(.timeline-event-marker)').filter(has_text='buyer bought 3 ACME')).to_be_visible()
    page.get_by_role("button", name="Overview", exact=True).click()
    page.locator(".state-changes > summary").click()
    expect(page.locator(".state-changes")).to_contain_text("$400.00 USD")
    page.get_by_label("State participant", exact=True).select_option("ai_buyer")
    expect(page.locator(".state-changes tbody")).to_contain_text("$200.00 USD")
    expect(page.locator(".state-changes tbody")).to_contain_text("$100.00 USD")
    page.set_viewport_size({"width":390,"height":844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path="data/ui-evidence/vertical-learning-mobile.png", full_page=True)
    assert errors == []


def test_vertical_timeline_paging_and_time_filter(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_label("Show routine events", exact=True).check()
    expect(page.locator(".run-activity")).to_contain_text("more matches available")
    first = page.locator(".activity-feed .activity-card").first
    initial = first.text_content()
    more = page.get_by_role("button", name="Next activity page")
    # Unapplied edits must not invalidate the cursor for the displayed range.
    page.get_by_label("Timeline axis", exact=True).select_option("time")
    page.get_by_label("Overview from · seconds", exact=True).fill("99")
    more.click()
    expect(first).not_to_have_text(initial)
    assert page.locator(".activity-card").count() <= 50
    page.get_by_label("Overview from · seconds", exact=True).fill("3")
    page.get_by_role("button", name="Apply overview range", exact=True).click()
    expect(page.locator(".activity-feed time").first).to_have_text("3.0 seconds")
    page.get_by_label("Overview from · seconds", exact=True).fill("5")
    page.get_by_label("Overview through · seconds", exact=True).fill("1")
    page.get_by_role("button", name="Apply overview range").click()
    expect(page.locator("#notice")).to_contain_text("Overview end must follow")
    assert errors == []


def test_delivery_explains_content_and_links_recorded_knowledge(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_label("Show routine events", exact=True).check()
    page.locator(".activity-feed").get_by_role("button", name="Information delivered", exact=False).first.click()
    panel = page.locator(".activity-panel")
    expect(panel.get_by_role("heading", name="Message delivered", exact=True)).to_be_visible()
    expect(panel).to_contain_text('Published market snapshot')
    expect(panel).to_contain_text("ACME")
    expect(panel.get_by_text('Message contents', exact=True)).to_be_visible()
    expect(panel.locator('.event-detail details[open]')).to_have_count(0)
    panel.get_by_role("button", name="Recorded observations for buyer", exact=True).click()
    expect(panel).to_contain_text("No recorded agent view is available at this boundary")
    expect(panel).not_to_contain_text("No compact observation projection is available for this pack")
    expect(panel.get_by_text("Full recorded agent observations", exact=True)).to_have_count(0)
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    panel.screenshot(path="data/ui-evidence/delivery-context.png")
    assert errors == []


def test_receipt_delivery_surfaces_action_without_opening_objects(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_label('Timeline axis').select_option('time')
    page.locator(".participant-filters").evaluate("e=>e.open=true")
    page.get_by_label("Selected agent", exact=True).select_option("ai_buyer")
    page.locator('.activity-card > button:not(.timeline-event-marker)').filter(has_text='Information delivered').filter(has_text='Action accepted confirmation').first.click()
    panel = page.locator(".activity-panel")
    expect(panel.get_by_text("Action acknowledged · Submit order", exact=True).first).to_be_visible()
    expect(panel).to_contain_text("$100.00 USD")
    expect(panel).to_contain_text("ACME")
    assert panel.locator("details[open]").count() == 0
    page.reload()
    expect(panel.get_by_text("Action acknowledged · Submit order", exact=True).first).to_be_visible()
    page.get_by_role("button", name="Overview", exact=True).click()
    expect(page.locator("#run-overview")).to_be_visible()
    page.get_by_role("button", name="Overview", exact=True).click()
    page.locator(".state-changes > summary").click()
    expect(page.locator(".state-changes th").last).to_have_text("Change last observed in snapshot")
    assert errors == []


def test_failed_range_and_agent_reads_can_retry(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_label("Timeline axis", exact=True).select_option("time")
    first = page.locator(".activity-feed .activity-card").first
    expect(first.locator("time")).to_have_text("0 seconds")
    initial = first.text_content()
    page.route("**/activity?**", lambda route: route.fulfill(status=500,
        content_type="application/json", body='{"error":{"message":"Temporary failure"}}'))
    page.get_by_label("Overview from · seconds", exact=True).fill("3")
    page.get_by_role("button", name="Apply overview range").click()
    expect(page.locator(".run-activity")).to_contain_text("Could not load activity")
    expect(first).to_have_text(initial)
    page.unroute("**/activity?**")
    page.get_by_role("button", name="Apply overview range").click()
    page.locator('.activity-feed .activity-card > button:not(.timeline-event-marker)').filter(has_text='buyer bought 3 ACME').click()
    panel = page.locator(".activity-panel")
    page.route("**/inspection", lambda route: route.fulfill(status=500,
        content_type="application/json", body='{"error":{"message":"Temporary failure"}}'))
    panel.get_by_role("button", name="Recorded observations for buyer", exact=True).click()
    expect(panel).to_contain_text("Could not load agent observations")
    page.unroute("**/inspection")
    panel.get_by_role("button", name="Recorded observations for buyer", exact=True).click()
    expect(panel).to_contain_text("What buyer observed")
    assert errors == []


def test_expanded_detail_layout_and_long_pack_text(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_label("Timeline axis", exact=True).select_option("time")
    page.get_by_label("Overview from · seconds", exact=True).fill("3")
    page.get_by_role("button", name="Apply overview range").click()
    expect(page.locator(".activity-feed time").first).to_have_text("3.0 seconds")
    page.locator('.activity-feed .activity-card > button:not(.timeline-event-marker)').filter(has_text='buyer bought 3 ACME').click()
    panel = page.locator(".activity-panel")
    expect(panel).to_contain_text("Action accepted")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    panel.evaluate("e => e.scrollIntoView({block:'start'})")
    page.screenshot(path="data/ui-evidence/audit-trade-desktop.png")
    panel.get_by_text("Technical record", exact=True).click()
    # Stress the same generic renderer with long scenario-owned text and tokens.
    page.evaluate("""() => document.querySelector('.activity-panel').append(window.quorum.eventSummary({
        type:'custom', sim_time_us:'3000000', presentation:{title:'Long scenario observation',
        fields:{['Observation '+ 'label'.repeat(15)]:'unbroken'.repeat(60),
        'Explanation':'A long research observation. '.repeat(30)}}}))""")
    for width in (1440, 1024, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 900})
        panel.evaluate("e => {e.scrollIntoView({block:'start'});e.scrollTop=e.scrollHeight;}")
        if width <= 900:
            panel.locator(".event-summary").last.evaluate("e => e.scrollIntoView({block:'end'})")
        close = panel.get_by_role("button", name="Close detail")
        assert close.evaluate("e => {const r=e.getBoundingClientRect();return r.top>=0 && r.bottom<=innerHeight;}"), width
        page.screenshot(path=f"data/ui-evidence/audit-detail-{width}.png")
        expect(panel).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
        assert panel.evaluate("e => e.scrollWidth <= e.clientWidth + 1"), width
        assert panel.locator(".event-facts dt, .event-facts dd").evaluate_all(
            "nodes => nodes.every(e => e.scrollWidth <= e.clientWidth + 1)"), width
    panel.get_by_role("button", name="Close detail").click()
    expect(panel).to_be_hidden()
    assert errors == []


def test_filters_find_unloaded_events_and_overview_charts_navigate(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = learning_run(explorer_store)
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    expect(page.get_by_role("button", name="Charts", exact=True)).to_be_visible()
    assert page.locator(".inspection-lane").count() == 0
    page.get_by_label("Show routine events", exact=True).check()
    expect(page.locator(".run-activity")).to_contain_text("more matches available")
    expect(page.locator('.activity-feed .activity-card > button:not(.timeline-event-marker)').filter(has_text='ai_buyer bought 1 ACME')).to_have_count(0)
    page.locator(".participant-filters").evaluate("e=>e.open=true")
    page.get_by_label("Selected agent", exact=True).select_option("ai_buyer")
    page.locator(".category-bubbles button").filter(has_text="Trade").click()
    expect(page.locator(".run-activity")).to_contain_text("1 matching events")
    expect(page.locator('.activity-feed .activity-card > button:not(.timeline-event-marker)').filter(has_text='ai_buyer bought 1 ACME')).to_be_visible()
    expect(page.get_by_role("button", name="Next activity page")).to_be_hidden()
    page.locator(".participant-filters").evaluate("e=>e.open=true")
    page.get_by_label("Selected agent", exact=True).select_option("")
    page.locator(".category-bubbles button").filter(has_text="All events").click()
    page.get_by_label("Timeline axis", exact=True).select_option("time")
    page.get_by_role("button", name="Charts", exact=True).click()
    page.get_by_role("button", name="Show recorded charts", exact=True).click()
    page.get_by_label("Chart series", exact=True).select_option("market.price:ACME")
    expect(page.locator(".run-charts circle")).to_have_count(5)
    page.locator(".run-charts circle").first.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".run-charts .metric-explanation")).to_contain_text("recorded 1.0 seconds: 100 USD")
    expect(page.locator(".run-charts circle")).to_have_count(1)
    expect(page.get_by_label("Overview from · seconds", exact=True)).not_to_have_value("0")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.locator(".run-charts").screenshot(path="data/ui-evidence/overview-charts.png")
    assert errors == []


def test_communication_switch_alarm_and_chart(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    run = EngineRuns(explorer_store).execute(load_config(Path("configs/communication_switches.yaml")))
    page.evaluate("id => window.quorum.openRun(id)", run["run_id"])
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.locator(".category-bubbles button").filter(has_text="Communication").click()
    expect(page.locator(".activity-feed")).to_contain_text("Consumed method changed from text to vector")
    page.get_by_role("button", name="Charts", exact=True).click()
    charts = page.locator(".run-charts")
    charts.get_by_role("button", name="Show recorded charts").click()
    charts.get_by_label("Chart series", exact=True).select_option("communication.consumption_switches")
    expect(charts.locator("svg circle[role=button]")).to_have_count(6)
    assert errors == []
