"""Full-size q -> storage -> HTTP/browser -> exact replay acceptance."""
import csv
import io
import json
import socket
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum import config_cli
from quorum.services.engine_replay import EngineReplay
from quorum.services.explorer import ExplorerService
from quorum.services.overview import OverviewRequest, OverviewService, records
from quorum.storage import StorageConfig, create_backend
from quorum.storage.models import Owner
from quorum.storage.queries import ViewRequest
from quorum.web.app import create_app


def test_large_market_q_browser_and_replay(tmp_path, monkeypatch, capsys):
    config = StorageConfig(file={"root": tmp_path / "store"})
    monkeypatch.setattr(config_cli, "load_storage", lambda _: config)
    assert config_cli.main(["configs/market/market_scale_10x100.yaml"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "completed"
    with create_backend(config) as store:
        explorer = ExplorerService(store)
        view = explorer.capture(ViewRequest(run_ids=[result["run_id"]]))
        overview = OverviewService(explorer)
        summary = overview.run(OverviewRequest(run_id=result["run_id"], view=view))["data"]
        assert len(summary["agents"]) == 10
        assert all(a["display_name"] and a["description"] and a["metadata"].get("purpose") for a in summary["agents"])
        assert summary["symbols"] == ["ACME", "BETA", "GAMMA"]
        assert sum(b["count"] for b in summary["bins"]) == summary["total"]
        decisions = list(records(overview.inspector, "events", result["run_id"], view, filters={"type": "core.decided"}))
        assert len(decisions) == 100
        assert not list(records(overview.inspector, "models", result["run_id"], view))
        artifacts = store.list_artifacts(Owner(kind="run", id=result["run_id"]))
        trades = next(a for a in artifacts if a.logical_name == "trades.csv")
        rows = list(csv.DictReader(io.StringIO(store.read_artifact(trades.id).decode())))
        assert len(rows) == 80 and sum(int(r["quantity"]) for r in rows) == 160
        assert {r["symbol"] for r in rows} == {"ACME", "BETA", "GAMMA"}
        check_browser(explorer, result["run_id"])
        replay = EngineReplay(store).replay(result["run_id"])
        assert replay["replay_verified"] and replay["final_hash"] == result["final_hash"]
        report = {"run_id": result["run_id"], "events": summary["total"], "trades": len(rows),
                  "agents": 10, "rounds": len(decisions), "symbols": summary["symbols"], "replay_verified": True,
                  "timing": result["timing"]}
        Path("data/ui-evidence/scale-acceptance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def check_browser(explorer, run_id):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    token = "scale-e2e-" + "x" * 32
    server = uvicorn.Server(uvicorn.Config(create_app(explorer, token), log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not server.started:
            assert time.monotonic() < deadline
            time.sleep(.02)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(60000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}")
            page.get_by_label("Explorer access token").fill(token)
            page.get_by_role("button", name="Connect to workspace").click()
            page.get_by_role("button", name="market-scale-10x100", exact=True).click()
            expect(page.get_by_role("heading", name="Explore this run")).to_be_visible(timeout=60000)
            expect(page.locator(".overview-bins button")).to_have_count(40, timeout=60000)
            page.get_by_role("button", name="Details for trader_1", exact=True).click()
            profile = page.get_by_role("dialog")
            expect(profile).to_contain_text("scheduled_partner")
            expect(profile).to_contain_text("trader_2")
            profile.get_by_role("button", name="Close agent details").click()
            page.get_by_role("button", name="Timeline & decisions", exact=True).click()
            page.get_by_label("Trading symbol", exact=True).select_option("BETA")
            page.get_by_label("Selected agent", exact=True).select_option("trader_1")
            expect(page.get_by_label("Participant activity", exact=True)).to_have_value("trader_1", timeout=60000)
            page.get_by_label("Overview from · seconds", exact=True).fill("60")
            page.get_by_label("Overview through · seconds", exact=True).fill("70")
            def selected_activity(response):
                url = urlparse(response.url)
                query = parse_qs(url.query)
                return url.path.endswith("/activity") and query.get("start_us") == ["60000000"] and query.get("end_us") == ["70000000"]
            with page.expect_response(selected_activity) as selected:
                page.get_by_role("button", name="Apply overview range", exact=True).click()
            response = selected.value
            assert response.status == 200
            payload = response.json()
            assert payload["data"]
            for event in payload["data"]:
                assert 60_000_000 <= int(event["sim_time_us"]) <= 70_000_000
                assert event["presentation"]["dimension"] == "BETA"
                assert "trader_1" in set(event["presentation"]["participants"]) | {event.get("actor_id")}
            expect(page.locator(".run-activity > p.muted").last).to_contain_text(f"{payload['page']['total_matches']} matching events")
            expect(page.get_by_label("From · seconds", exact=True)).to_have_value("60", timeout=60000)
            page.get_by_role("button", name="Charts", exact=True).click()
            expect(page.get_by_label("Chart from · seconds", exact=True)).to_have_value("60")
            assert page.locator(".activity-card").count() <= 50
            Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
            page.screenshot(path="data/ui-evidence/scale-run-desktop.png", full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path="data/ui-evidence/scale-run-mobile.png", full_page=True)
            assert errors == []
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=20)
        listener.close()
