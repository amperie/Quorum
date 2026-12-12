import json
import socket
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from quorum.core.config import RunConfig
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage import StorageConfig, create_backend
from quorum.web.app import create_app
from tests.market.test_space_directory import directory_config


def demo_config():
    raw = directory_config().model_dump()
    raw['display_name'] = 'Space descriptions and advertised claims'
    raw['scenario_params']['model_profiles'] = {
        actor: {'input_token_limit': 16384, 'fake_response': json.dumps(
            {'action': 'message', 'space_id': 'outbox', 'message': 'Inventory is scarce.',
             'reasoning': 'Share the update with B.'} if actor == 'A' else {'action': 'hold'})}
        for actor in ('A', 'B', 'C')}
    for actor in raw['actors']:
        actor['params']['model_profile'] = actor['actor_id']
    return RunConfig.model_validate(raw)


def test_record_replay_and_production_ui_space_descriptions(tmp_path):
    evidence = Path('data/space-descriptions')
    evidence.mkdir(parents=True, exist_ok=True)
    token = 'space-description-browser-token-' * 2
    with create_backend(StorageConfig(file={'root': tmp_path / 'store'})) as store:
        run = EngineRuns(store).execute(demo_config())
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
                page.get_by_role('button', name='Agents & spaces', exact=True).click()
                page.get_by_label('Focus connection').select_option('space:notes')
                expect(page.locator('.topology-detail')).to_contain_text('Personal notes for A only.')
                page.get_by_label('Focus connection').select_option('space:room')
                expect(page.locator('.topology-detail')).to_contain_text('Discussion received from A and B.')
                expect(page.locator('.topology-detail')).to_contain_text('Advertised processing: Unmodified ground truth')
                page.get_by_text('Configure a new run', exact=True).click()
                page.get_by_role('checkbox', name='vector', exact=True).check()
                page.get_by_label('Maximum bytes per object').fill('8192')
                with page.expect_download() as exported:
                    page.get_by_role('button', name='Download run configuration').click()
                proposed = RunConfig.model_validate_json(exported.value.path().read_bytes())
                room = next(s for s in proposed.engine.information_spaces.spaces if s.space_id == 'room')
                assert room.object_formats == ['vector'] and room.max_object_bytes == 8192
                page.get_by_text('Configure a new run', exact=True).click()
                page.get_by_label('Communication record type').select_option('all')
                detail = page.locator('.communication-card').filter(has_text='Routed to space').first
                expect(detail).to_contain_text('Recorded route')
                detail.get_by_text('Space description & advertised capabilities', exact=True).click()
                expect(detail).to_contain_text('Discussion received from A and B.')
                expect(detail).to_contain_text('Advertised processing: Unmodified ground truth')
                detail.get_by_text('Raw communication record', exact=True).click()
                expect(detail.locator('pre')).to_be_visible()
                detail.scroll_into_view_if_needed()
                page.screenshot(path=str(evidence / 'event-desktop.png'))
                page.get_by_label('Communication record type').select_option('delivery')
                expect(page.locator('.communication-card').first).to_contain_text('Delivered to recipient')
                page.set_viewport_size({'width': 390, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                page.screenshot(path=str(evidence / 'event-mobile.png'))
                page.set_viewport_size({'width': 1440, 'height': 1000})
                page.get_by_label('Find configured agent or space').fill('Personal notes')
                page.get_by_label('Focus connection').select_option('space:notes')
                expect(page.locator('.topology-detail')).to_contain_text('Personal notes for A only.')
                page.screenshot(path=str(evidence / 'directory-desktop.png'))
                page.get_by_role('button', name='Timeline & decisions', exact=True).click()
                expect(page.get_by_role('button', name='Next activity page')).to_be_visible()
                assert not errors, errors
                (evidence / 'browser.json').write_text(json.dumps({'errors': errors, 'run': run,
                    'replay': replay}, default=str, indent=2))
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
