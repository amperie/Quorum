import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app
from tests.test_market_run_summary import trading_config


def test_market_summary_trades_decisions_and_prompts(tmp_path):
    output = Path("data/validation/market-summary")
    output.mkdir(parents=True, exist_ok=True)
    with create_backend(StorageConfig(file={"root": tmp_path / "source"})) as source:
        config = trading_config()
        config = config.model_copy(update={"engine": config.engine.model_copy(update={
            "end_time_us": 3000000, "decision_interval_us": 1000000})})
        run = EngineRuns(source).execute(config)
        bundle = tmp_path / "run.zip"
        source.export_bundle(bundle)
    token = "critical-analysis-browser-token-" * 2
    with create_backend(StorageConfig(file={"root": tmp_path / "target"})) as target:
        target.publish_bundle(bundle, key="browser")
        server = uvicorn.Server(uvicorn.Config(create_app(ExplorerService(target), token), log_level="warning"))
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 20
            while not server.started:
                assert time.monotonic() < deadline
                time.sleep(.02)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 1000})
                errors = []
                requests = []
                page.on("request", lambda request: requests.append(request.url))
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{listener.getsockname()[1]}")
                page.get_by_label("Explorer access token").fill(token)
                page.get_by_role("button", name="Connect to workspace").click()
                expect(page.locator("#workspace")).to_be_visible()
                pending_navigation = []
                page.route("**/navigation", lambda route: pending_navigation.append(route))
                page.evaluate("id=>window.quorum.openRun(id)", run["run_id"])
                expect(page.locator(".critical-run")).to_be_visible()
                expect(page.get_by_role("heading", name="Trading summary")).to_be_visible()
                expect(page.get_by_role("region", name="Agent ownership swimlanes")).to_be_visible()
                expect(page.locator('svg[aria-label="ACME price chart"]')).to_be_visible()
                expect(page.locator(".summary-metric svg")).to_have_count(3)
                assert pending_navigation, "Run details must render with navigation still pending"
                assert sum("/views?" in url for url in requests) == 1
                pending_navigation.pop().continue_()
                page.unroute("**/navigation")
                toggle = page.get_by_role("button", name="Show transfer lines", exact=True)
                expect(toggle).to_have_attribute("aria-pressed", "false")
                expect(page.locator(".transfer-edge").first).not_to_be_visible()
                page.locator(".trade-node").first.hover()
                expect(page.locator(".transfer-edge.is-active")).to_have_count(1)
                expect(page.locator(".transfer-edge.is-active")).to_be_visible()
                toggle.hover()
                expect(page.locator(".transfer-edge.is-active")).to_have_count(0)
                assert not any("critical-content" in url for url in requests)
                page.locator(".market-summary").screenshot(path=str(output / "swimlanes-desktop.png"))
                # A metric point and its lane cursor share exactly the same x coordinate.
                page.locator('svg[aria-label="ACME price chart"] [role="button"]').first.press("Enter")
                expect(page.locator(".summary-cursor")).to_have_count(4)
                assert len(set(page.locator(".summary-cursor").evaluate_all("nodes=>nodes.map(n=>n.getAttribute('x1'))"))) == 1
                page.get_by_role("button", name="Focus timeline here", exact=True).click()
                expect(page.get_by_label("From round", exact=True)).to_have_value("1")
                expect(page.get_by_label("Through round", exact=True)).to_have_value("1")
                expect(page.locator('svg[aria-label="ACME holdings and transfers"] [aria-label*="decision 2"]')).to_have_count(0)
                page.get_by_role("button", name="Full run", exact=True).click()
                page.get_by_text("Agents · 3 of 3 shown", exact=True).click()
                page.locator(".summary-agents input").last.uncheck()
                expect(page.locator('svg[aria-label="ACME holdings and transfers"] [aria-label*="C decision"]')).to_have_count(0)
                page.get_by_role("button", name="Show all agents", exact=True).click()
                page.get_by_text("Trades in this range", exact=False).click()
                page.get_by_role("button", name="Trade details", exact=True).first.click()
                dialog = page.get_by_role("dialog", name="Trade details")
                expect(dialog).to_contain_text("B sold to A")
                expect(dialog).to_contain_text("10 \u2192 11")
                expect(dialog).to_contain_text("10 \u2192 9")
                expect(dialog.get_by_text("Complete recorded data", exact=True).locator("..")).not_to_have_attribute("open", "")
                dialog.locator(".summary-decision details summary").first.click()
                observation = dialog.get_by_role("region", name="Recorded market inputs")
                expect(observation).to_contain_text("Visible bids")
                expect(observation).to_contain_text("10 held")
                expect(observation).to_contain_text("Own active orders")
                expect(observation.locator("pre")).to_have_count(0)
                observation.get_by_text("All recorded observation fields").click()
                expect(observation.locator("pre")).to_contain_text('"market_time_us"')
                observation.get_by_text("All recorded observation fields").click()
                dialog.get_by_text("Full prompt, history and response").click()
                expect(dialog.get_by_role("heading", name="Framework system prompt")).to_be_visible()
                expect(dialog.locator(".model-call-readable pre").first).not_to_be_empty()
                page.screenshot(path=str(output / "trade-details-desktop.png"))
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(output / "trade-details-mobile.png"))
                page.get_by_role("button", name="Close details", exact=True).click()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                page.screenshot(path=str(output / "swimlanes-mobile.png"))
                page.set_viewport_size({"width": 1440, "height": 1000})
                expect(page.locator(".decision-marker")).to_have_count(0)
                # Synthetic stress fixture: 100 rounds, 10 agents, 1,000 decisions,
                # and 300 nearby trades. This tests rendering, not model performance.
                expected_pairs = {}
                def dense_summary(route):
                    response = route.fetch()
                    body = response.json()
                    data = body["data"]
                    data["agents"] = [f"agent_{i}" for i in range(10)]
                    data["initial"] = {"ACME": {a: 20 for a in data["agents"]}}
                    data["decisions"] = [dict(id=f"{a}:{r}", actor_id=a, decision_index=r,
                        time_us=r * 30000, actions=[], model_calls=[]) for r in range(100) for a in data["agents"]]
                    inventory = dict(data["initial"]["ACME"])
                    trades = []
                    for i in range(300):
                        seller, buyer = data["agents"][i % 10], data["agents"][(i + 1) % 10]
                        if i % 30 == 1:
                            seller, buyer = buyer, seller
                        trade = dict(trade_id=f"synthetic-{i}", symbol="ACME", time_us=(i // 3) * 30000 + i % 3,
                            buyer=buyer, seller=seller, quantity=1, price=10000, buyer_fee=0, seller_fee=0,
                            buyer_before=inventory[buyer], seller_before=inventory[seller], buy_decision=None, sell_decision=None)
                        inventory[buyer] += 1
                        inventory[seller] -= 1
                        trades.append({**trade, "buyer_after": inventory[buyer], "seller_after": inventory[seller]})
                    data["transfers"] = trades
                    expected_pairs.clear()
                    for trade in trades:
                        pair = (trade["seller"], trade["buyer"])
                        expected_pairs[pair] = expected_pairs.get(pair, 0) + trade["quantity"]
                    route.fulfill(response=response, json=body)

                def dense_views(route):
                    response = route.fetch()
                    body = response.json()
                    body["data"]["decision_axis"]["steps"] = [str(i * 30000) for i in range(100)]
                    route.fulfill(response=response, json=body)

                summary_url = f"**/runs/{run['run_id']}/run-summary?*"
                views_url = f"**/runs/{run['run_id']}/views?*"
                page.route(summary_url, dense_summary)
                page.route(views_url, dense_views)
                page.reload()
                lane = page.locator('svg[aria-label="ACME holdings and transfers"]')
                expect(lane).to_be_visible()
                expect(page.locator(".summary-metric svg")).to_have_count(3)
                expect(lane.locator(".starting-shares").first).to_contain_text("Start: 20 shares")
                expect(lane.locator(".decision-marker")).to_have_count(0)
                expect(page.get_by_label("Through round", exact=True)).to_have_value("100")
                expect(page.get_by_text("Trades in this range (300)", exact=True)).to_be_visible()
                assert lane.locator('[role="button"]').count() > 0
                assert lane.locator('[role="button"]').count() < 1000
                links = lane.locator(".grouped-transfer")
                assert links.count() > 0
                actual_pairs = {}
                for link in links.evaluate_all("nodes=>nodes.map(n=>({...n.dataset}))"):
                    pair = (link["seller"], link["buyer"])
                    actual_pairs[pair] = actual_pairs.get(pair, 0) + int(link["quantity"])
                assert actual_pairs == expected_pairs
                expect(links.first).not_to_be_visible()
                node = lane.locator(".trade-node").first
                node.hover()
                expect(page.locator(".decision-preview")).to_have_count(0)
                assert lane.locator(".grouped-transfer.is-active").count() > 0
                assert lane.locator(".grouped-transfer.is-hidden").count() > 0
                assert lane.locator(".grouped-transfer.is-active").evaluate_all(
                    "nodes=>nodes.every(n=>n.dataset.seller==='agent_0'||n.dataset.buyer==='agent_0')")
                page.screenshot(path=str(output / "transfer-hover.png"))
                toggle.hover()
                expect(lane.locator(".grouped-transfer.is-active")).to_have_count(0)
                node.focus()
                assert lane.locator(".grouped-transfer.is-active").count() > 0
                toggle.click()
                expect(toggle).to_have_attribute("aria-pressed", "true")
                expect(lane.locator(".transfer-edge.is-hidden")).to_have_count(0)
                expect(links.first).to_be_visible()
                toggle.click()
                expect(links.first).not_to_be_visible()
                node.focus()
                assert lane.locator(".grouped-transfer.is-active").count() > 0
                toggle.click()
                links.first.press("Enter")
                expect(page.get_by_role("dialog", name="Grouped activity")).to_be_visible()
                page.get_by_role("dialog", name="Grouped activity").get_by_role("button").nth(1).click()
                expect(page.get_by_role("dialog", name="Trade details")).to_be_visible()
                page.get_by_role("button", name="Close details", exact=True).click()
                lane.locator('[aria-label*="nearby trades"]').first.press("Enter")
                expect(page.get_by_role("dialog", name="Grouped activity")).to_be_visible()
                page.get_by_role("button", name="Close group", exact=True).click()
                lane.screenshot(path=str(output / "dense-100-rounds.png"))
                page.unroute(summary_url, dense_summary)
                page.unroute(views_url, dense_views)
                def unavailable_summary(route):
                    route.fulfill(json={"data": None})
                page.route(summary_url, unavailable_summary)
                page.reload()
                # The optional summary is missing, but the recorded v2 answer remains valid.
                expect(page.get_by_role("heading", name="How much trading occurred during this run?")).to_be_visible()
                expect(page.get_by_role("heading", name="Trading summary")).to_have_count(0)
                page.get_by_role("button", name="Timeline & decisions", exact=True).click()
                expect(page.get_by_role("heading", name="Timeline & decisions", exact=True)).to_be_visible()
                # A legacy-only response with no answer still uses the original timeline fallback.
                def legacy_story(route):
                    response = route.fetch()
                    body = response.json()
                    body["data"].pop("research_views", None)
                    route.fulfill(response=response, json=body)
                page.route("**/experiment-summary", legacy_story)
                page.reload()
                expect(page.get_by_role("heading", name="Timeline & decisions", exact=True)).to_be_visible()
                expect(page.get_by_role("button", name="Summary", exact=True)).to_have_count(0)
                page.unroute("**/experiment-summary", legacy_story)
                page.unroute(summary_url, unavailable_summary)
                page.reload()
                expect(page.get_by_role("heading", name="Trading summary")).to_be_visible()
                # The same summary remains accessible after full history is materialized.
                page.get_by_role("button", name="Materialize full history", exact=True).click()
                page.get_by_role("button", name="Open materialized history").wait_for(timeout=30000)
                page.get_by_role("button", name="Open materialized history").click()
                expect(page.get_by_role("heading", name="Trading summary")).to_be_visible()
                page.locator(".market-summary").screenshot(path=str(output / "materialized-summary.png"))
                assert not errors, errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=20)
            listener.close()
