"""Real user tasks, recorded fixture oracles, and HTTP wire compatibility."""
from pathlib import Path

from playwright.sync_api import expect

from quorum.core.config import load_config
from quorum.services.engine_experiments import EngineExperiments
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_question_first_answers_and_evidence(browser_app, explorer_store):
    page, toy, errors = browser_app
    login(page)
    market = EngineExperiments(explorer_store).execute(load_config(Path("tests/market/fixtures/efficiency_two_agents.yaml")), [7], arms=[{"arm_id": "baseline"}])
    market_id = market["runs"][0]["run_id"]
    # Record before pinning the first run; refresh discovery to the new revision.
    page.get_by_role("button", name="Refresh", exact=True).click()
    expect(page.locator(f'#runs button[data-run-name*="{market_id[:8]}"]')).to_be_visible()
    output = Path("runs/ux-baseline")
    output.mkdir(parents=True, exist_ok=True)
    toy_id = toy["runs"][0]["run_id"]
    # Choose the recorded run through the real discovery list, not a JS hook.
    page.locator(f'#runs button[data-run-name*="{toy_id[:8]}"]').click()
    expect(page.get_by_role("heading", name="How many resource transfers completed, and where did the resources end up?")).to_be_visible()
    primary = page.locator(".answer-primary")
    expect(primary).to_contain_text("Completed transfers")
    expect(primary).to_contain_text("1 transfers")
    expect(page.get_by_label("Supporting measurements")).to_contain_text("3 toy units")
    expect(page.get_by_label("Supporting measurements")).to_contain_text("2 toy units")
    expect(page.get_by_role("button", name="Diagnostics", exact=True)).to_have_count(0)
    assert primary.bounding_box()["y"] < page.locator(".shared-filters").bounding_box()["y"]
    # No exact evidence request until deliberately disclosed.
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    primary.locator("summary").press("Enter")
    expect(primary.get_by_text("Accepted transfers during this run.")).to_be_visible()
    assert not any("/metrics?" in url for url in requests)
    primary.get_by_role("button", name="Inspect recorded metric").click()
    expect(primary.get_by_role("heading", name="Exact recorded measurement")).to_be_visible()
    expect(primary.locator(".answer-source")).to_contain_text("successful_transfers")
    expect(primary.locator(".answer-source dd").first).to_have_text("1")
    page.screenshot(path=str(output / "verified-toy-evidence.png"), full_page=True)
    # Switch via real discovery and verify persistence across reload.
    page.get_by_role("button", name="Back to runs").click()
    page.reload()
    page.locator(f'#runs button[data-run-name*="{market_id[:8]}"]').click(timeout=25000)
    expect(page.get_by_role("heading", name="How much of the available allocation gains did trading capture?")).to_be_visible()
    expect(primary).to_contain_text("65.38")  # independent fixed seed oracle: 680/1040*100
    context = page.get_by_label("Supporting measurements").first
    for label in ("$6.80", "$10.40", "4 shares"):
        expect(context).to_contain_text(label)
    advanced = page.locator(".answer-additional")
    expect(advanced).not_to_have_attribute("open", "")
    expect(advanced.get_by_role("heading", name="Recorded market samples")).not_to_be_visible()
    advanced.locator(":scope > summary").press("Enter")
    expect(advanced.get_by_role("heading", name="Recorded market samples")).to_be_visible()
    advanced.locator(":scope > summary").press("Enter")
    page.screenshot(path=str(output / "verified-market-desktop.png"), full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    expect(primary).to_be_visible()
    assert primary.locator(".answer-value").bounding_box()["y"] < 844
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    page.screenshot(path=str(output / "verified-market-mobile.png"), full_page=True)
    assert not errors
