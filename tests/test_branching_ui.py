from pathlib import Path

from playwright.sync_api import expect

from quorum.services.engine_replay import EngineReplay
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_create_three_branches_review_launch_compare_and_replay(browser_app, explorer_store):
    page, manifest, errors = browser_app
    login(page)
    parent = manifest["runs"][0]["run_id"]
    page.evaluate("id=>window.quorum.openRun(id)", parent)
    page.get_by_text("Branch this run", exact=True).click()
    root = page.locator("#branch-controls")
    expect(root.get_by_label("Fork before round (zero-based)")).to_be_visible()
    root.get_by_label("Change", exact=True).nth(1).select_option("Decision")
    root.get_by_label("Actor", exact=True).select_option("A")
    root.get_by_label("Action", exact=True).select_option("toy.transfer")
    root.get_by_label("quantity", exact=True).fill("1")
    root.get_by_label("recipient", exact=True).fill("B")
    root.get_by_role("button", name="Add alternative", exact=True).click()
    root.get_by_label("Change", exact=True).nth(2).select_option("None")
    root.get_by_role("button", name="Review branches", exact=True).click()
    expect(root.locator("pre")).to_contain_text("override A")
    root.get_by_role("button", name="Launch reviewed branches", exact=True).click()
    expect(root.get_by_role("button", name="Compare branches", exact=True)).to_be_visible(timeout=120000)
    root.get_by_role("button", name="Compare branches", exact=True).click()
    expect(page.locator("#comparison h2")).to_have_text("Compare branches", timeout=30000)
    expect(page.get_by_label("Baseline run", exact=True)).to_be_visible()
    ids = page.evaluate("window.quorum.state.page.comparison")
    assert len(ids) == 3
    page.reload()
    expect(page.locator("#comparison h2")).to_have_text("Compare branches", timeout=30000)
    for run_id in ids:
        assert EngineReplay(explorer_store).replay(run_id)["replay_verified"]
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.screenshot(path="data/ui-evidence/run-branching.png", full_page=True)
    assert errors == []


def test_market_branch_charts_use_real_recorded_series(browser_app, explorer_store):
    from quorum.core.config import load_config
    from quorum.services.branching import BranchingService
    from quorum.services.engine_runs import EngineRuns

    page, _, errors = browser_app
    login(page)
    parent = EngineRuns(explorer_store).execute(load_config(Path("configs/market/market_first_trade.yaml")))
    service = BranchingService(explorer_store)
    checkpoint = service.checkpoint(parent["run_id"], 1)
    children = [service.launch(parent["run_id"], checkpoint["id"], {"name": name, "seed": 1}, name)["run_id"]
                for name in ("Baseline", "Alternative A", "Alternative B")]
    # Analysis must use recorded lineage; it must not construct an execution engine.
    page.route("**/branch-options", lambda route: route.abort())
    page.evaluate("ids=>window.compareBranchRuns(ids)", children)
    page.get_by_role("button", name="Show recorded charts", exact=True).click()
    page.get_by_label("Chart series", exact=True).select_option("market.price:ACME")
    expect(page.locator(".chart-box polyline")).to_have_count(3)
    expect(page.locator('[aria-label="Fork point"]')).to_have_count(1)
    page.get_by_label("2. Alternative A", exact=True).uncheck()
    expect(page.locator(".chart-box polyline")).to_have_count(2)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator(".chart-box").screenshot(path="data/ui-evidence/branch-chart-mobile.png")
    assert errors == []
