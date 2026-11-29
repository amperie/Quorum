import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect
from pydantic import ValidationError

from quorum.core.config import ActorConfig, RunConfig, load_config
from quorum.core.extensions import load_plugin
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage.models import Owner
from quorum.web.app import create_app
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store


def described_run():
    data = load_config(Path("configs/toy.yaml")).model_dump()
    data["actors"][0].update(display_name="Sender Alpha", description="Supplies transfers for the baseline.",
                             metadata={"purpose": "Exercise message delivery", "team": "Senders"})
    return RunConfig.model_validate(data)


def test_agent_metadata_defaults_and_types():
    actor = ActorConfig(actor_id="a", policy="idle")
    assert actor.description == actor.display_name == "" and actor.metadata == {}
    with pytest.raises(ValidationError):
        ActorConfig(actor_id="a", policy="idle", metadata={"purpose": 12})
    config = load_config(Path("configs/market/market_scale_10x100.yaml"))
    assert len(config.actors) == 10
    assert all(a.display_name and a.description and a.metadata["purpose"] for a in config.actors)
    assert {a.metadata["role"] for a in config.actors} == {"Liquidity provider", "Scripted sell trader", "Scripted buy trader"}


def test_metadata_survives_storage_manifests_api_and_replay(explorer_store):
    config = described_run()
    result = EngineRuns(explorer_store).execute(config)
    run_id = result["run_id"]
    recorded = explorer_store.get_run(run_id)["config_json"]["actors"][0]
    assert recorded == load_plugin(config.scenario).resolve(config).actors[0].model_dump()
    artifacts = {a.logical_name: a.id for a in explorer_store.list_artifacts(Owner(kind="run", id=run_id))}
    for name in ("manifest.initial.json", "manifest.final.json"):
        manifest = json.loads(explorer_store.read_artifact(artifacts[name]))
        assert manifest["inputs"]["actors"][0] == recorded
    # New service instances read durable records, not execution-time objects.
    client = TestClient(create_app(ExplorerService(explorer_store), TOKEN), base_url="http://localhost")
    client.headers["Authorization"] = "Bearer " + TOKEN
    view = client.post("/api/v1/read-views", json={"run_ids": [run_id]}).json()["data"]
    response = client.post("/api/v1/run-overview", json={"run_id": run_id, "view": view, "start_us": 100, "end_us": 101})
    assert response.status_code == 200
    agent = next(a for a in response.json()["data"]["agents"] if a["id"] == recorded["actor_id"])
    assert agent["events"] == 0 and agent["description"] == recorded["description"]
    assert agent["display_name"] == "Sender Alpha" and agent["metadata"] == recorded["metadata"]
    assert "params" not in agent
    saved = client.get(f"/api/v1/runs/{run_id}", params={"view": json.dumps(view)}).json()["data"]
    assert saved["config_json"]["actors"][0] == recorded
    assert EngineReplay(explorer_store).replay(run_id)["replay_verified"]


def test_agent_profile_search_config_and_mobile(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    data = described_run().model_dump()
    data["actors"][0]["metadata"]["literal"] = "<img src=x onerror=alert(1)>"
    result = EngineRuns(explorer_store).execute(RunConfig.model_validate(data))
    page.evaluate("id => window.quorum.openRun(id)", result["run_id"])
    table = page.locator(".scale-overview table")
    expect(table).to_contain_text("Sender Alpha")
    expect(table).to_contain_text("Supplies transfers for the baseline.")
    search = page.get_by_label("Search agents", exact=True)
    search.fill("Exercise message delivery")
    expect(table.locator("tr")).to_have_count(2)
    agent_id = data["actors"][0]["actor_id"]
    page.get_by_role("button", name=f"Details for {agent_id}", exact=True).click()
    dialog = page.get_by_role("dialog", name="Sender Alpha")
    expect(dialog).to_contain_text("Exercise message delivery")
    expect(dialog.locator("img")).to_have_count(0)
    dialog.get_by_text("Recorded agent configuration", exact=True).click()
    expect(dialog).to_contain_text("params")
    dialog.get_by_text("params · object", exact=True).click()
    expect(dialog).to_contain_text("Object · 0 entries")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert dialog.evaluate("e => e.scrollWidth <= e.clientWidth")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    dialog.screenshot(path="data/ui-evidence/agent-profile-mobile.png")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(page.get_by_role("button", name=f"Details for {agent_id}", exact=True)).to_be_focused()
    page.reload()
    expect(table).to_contain_text("Sender Alpha")
    assert errors == []
