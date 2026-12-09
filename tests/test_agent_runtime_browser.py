import json
import re
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.core.config import RunConfig, load_config
from quorum.core.models import AdapterResponse, FakeAdapter
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app
from tests.market.test_market_agent_runtime import loop_config, response


@pytest.mark.parametrize("study", [None, "negotiation", "stronger"])
def test_loop_runtime_record_replay_and_production_ui(tmp_path, monkeypatch, study):
    config, actor, description = loop_config(), "A", "Discussion shared with B."
    complete = response
    if study:
        name = "market_negotiation_smoke" if study == "negotiation" else "market_portfolio_stronger_smoke"
        raw = load_config(Path("configs/market") / (name + ".yaml")).model_dump()
        raw["engine"]["end_time_us"] = 2_000_000
        raw["engine"]["model_budget"]["require_usage"] = False
        for name in raw["scenario_params"]["model_profiles"]:
            raw["scenario_params"]["model_profiles"][name] = dict(model=name, input_token_limit=65536)
        room = next(s for s in raw["engine"]["information_spaces"]["spaces"] if s["writers"])
        actor, description = room["readers"][0], room["description"]
        config = RunConfig.model_validate(raw)
        def complete(request):
            if request.key.actor_id == actor and request.key.purpose == "agent_step:0":
                return AdapterResponse(text=json.dumps(dict(kind="tool", name="send_message",
                    arguments_json=json.dumps(dict(space_id=room["space_id"], text="A loop-authored message.")))))
            return AdapterResponse(text=json.dumps(dict(kind="final", final_json='{"action":"hold"}')))
    monkeypatch.setattr(FakeAdapter, "complete", lambda self, request, timeout_seconds: complete(request))
    evidence = Path('data/agent-runtime') / (study or "generic")
    evidence.mkdir(parents=True, exist_ok=True)
    token = 'space-description-browser-token-' * 2
    with create_backend(StorageConfig(file={'root': tmp_path / 'store'})) as store:
        run = EngineRuns(store).execute(config)
        assert run['status'] == 'completed'
        replay = EngineReplay(store).replay(run['run_id'])
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(create_app(ExplorerService(store), token),
            log_level='error', access_log=False, timeout_graceful_shutdown=2))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                assert time.monotonic() < deadline
                time.sleep(.02)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{listener.getsockname()[1]}')
                page.get_by_label('Explorer access token').fill(token)
                page.get_by_role('button', name='Connect to workspace').click()
                expect(page.locator('#workspace')).to_be_visible()
                page.evaluate('id=>window.quorum.openRun(id)', run['run_id'])
                page.get_by_role('button', name='Timeline & decisions', exact=True).click()
                page.locator('.category-bubbles button').filter(has_text='Decision').click()
                page.locator('.activity-card').filter(has_text='Tool · send_message').first.locator('button').first.click()
                detail = page.get_by_role('complementary', name='Interaction detail')
                expect(detail.locator('.event-runtime').first).to_be_visible()
                expect(detail).to_contain_text(description)
                expect(detail).to_contain_text('2 model calls · 1 tool calls · 1 final actions')
                detail.get_by_text('Tool arguments', exact=True).first.click()
                expect(detail).to_contain_text('A loop-authored message.')
                detail.get_by_text('Framework system prompt', exact=True).first.click()
                expect(detail.locator('.event-model').first).to_contain_text('Simulation tools stage proposals')
                detail.locator('.event-model').filter(has=page.locator('h4', has_text=re.compile(r'· ' + re.escape(actor) + r'$'))).nth(1).get_by_text('Conversation history', exact=True).click()
                expect(detail.locator('.event-model').filter(has=page.locator('h4', has_text=re.compile(r'· ' + re.escape(actor) + r'$'))).nth(1).locator('.event-evidence[open] .evidence-content > pre')).to_contain_text('send_message')
                expect(detail).to_contain_text('Intermediate tool request: send_message')
                expect(detail).not_to_contain_text('unspecified action')
                expect(detail).to_contain_text('Decision recorded; proposed actions execute separately.')
                detail.evaluate('el=>{el.scrollTop=0}')
                detail.scroll_into_view_if_needed()
                page.screenshot(path=str(evidence / 'runtime-desktop.png'))
                page.set_viewport_size({'width': 390, 'height': 844})
                detail.evaluate('el=>{el.scrollTop=0}')
                detail.scroll_into_view_if_needed()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                page.screenshot(path=str(evidence / 'runtime-mobile.png'))
                assert not errors, errors
                (evidence / 'browser.json').write_text(json.dumps({'errors': errors, 'run': run,
                    'replay': replay}, default=str, indent=2), encoding='utf-8')
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
