"""Automated structural accessibility regression on real recorded results."""
from pathlib import Path

from playwright.sync_api import expect

from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store

AXE = Path("frontend/node_modules/axe-core/axe.min.js")


def assert_accessible(page):
    assert AXE.is_file(), "Install locked frontend dependencies before UX tests"
    page.evaluate(AXE.read_text())
    violations = page.evaluate("""async () => (await axe.run(document, {runOnly:{type:'tag',
        values:['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa','best-practice']}})).violations
        .map(v => ({id:v.id, impact:v.impact, nodes:v.nodes.map(n=>({target:n.target,html:n.html}))}))""")
    assert not violations, (violations, page.locator("h1,h2,h3,h4").all_text_contents())


def test_real_run_discovery_outcome_mobile_and_experiment_accessibility(browser_app):
    page, manifest, errors = browser_app
    login(page)
    assert_accessible(page)
    experiment_id = manifest["experiment_id"]
    run_id = manifest["runs"][0]["run_id"]
    page.set_viewport_size({"width": 320, "height": 844})
    expect(page.locator(f'#runs button[data-run-name*="{run_id[:8]}"]')).to_be_visible()
    assert_accessible(page)
    page.locator(f'#runs button[data-run-name*="{run_id[:8]}"]').click()
    expect(page.locator(".answer-primary .answer-value")).to_be_visible()
    assert page.locator(".answer-primary .answer-value").bounding_box()["y"] < 844
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert_accessible(page)
    page.get_by_role("button", name="Back to runs").click()
    page.locator(f'#runs button[data-experiment-id="{experiment_id}"]').first.click()
    expect(page.get_by_role("heading", name="Across all recorded repetitions")).to_be_visible()
    expect(page.get_by_label("Compare outcome")).to_be_visible()
    assert_accessible(page)
    assert not errors
