import json
import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.core.models import FakeAdapter
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app
from tests.market.test_market_agent_runtime import loop_config, response


def test_loop_runtime_record_replay_and_production_ui(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeAdapter, "complete", lambda self, request, timeout_seconds: response(request))
    evidence = Path('data/agent-runtime')
    evidence.mkdir(parents=True, exist_ok=True)
    token = 'space-description-browser-token-' * 2
    with create_backend(StorageConfig(file={'root': tmp_path / 'store'})) as store:
        run = EngineRuns(store).execute(loop_config())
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
                expect(detail).to_contain_text('Discussion shared with B.')
                expect(detail).to_contain_text('2 model calls · 1 tool calls · 1 final actions')
                detail.get_by_text('Tool arguments', exact=True).first.click()
                expect(detail).to_contain_text('A loop-authored message.')
                detail.get_by_text('Framework system prompt', exact=True).first.click()
                expect(detail.locator('.event-model').first).to_contain_text('Simulation tools stage proposals')
                detail.locator('.event-model').filter(has_text='· A').nth(1).get_by_text('Conversation history', exact=True).click()
                expect(detail.locator('.event-model').filter(has_text='· A').nth(1).locator('.event-evidence[open] .evidence-content > pre')).to_contain_text('send_message')
                expect(detail).to_contain_text('Intermediate tool request: send_message')
                expect(detail).not_to_contain_text('unspecified action')
                expect(detail).to_contain_text('Decision recorded; proposed actions execute separately.')
                detail.evaluate('el=>{el.scrollTop=0}')
                detail.scroll_into_view_if_needed()
                page.screenshot(path=str(evidence / 'runtime-desktop.png'))
                page.set_viewport_size({'width': 390, 'height': 844})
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
