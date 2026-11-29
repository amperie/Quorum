"""Real engine -> spaces -> durable storage -> HTTP/browser -> exact replay."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect

from quorum.core.config import load_config
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.services.explorer import ExplorerService
from quorum.storage.models import Owner
from quorum.web.app import create_app
from tests.market.test_efficiency_outputs import EXAMPLE
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store


def test_market_efficiency_storage_http_and_replay(explorer_store):
    result = EngineRuns(explorer_store).execute(load_config(EXAMPLE))
    assert result['status'] == 'completed'
    run_id = result['run_id']
    artifacts = {a.logical_name: a.id for a in explorer_store.list_artifacts(Owner(kind='run', id=run_id))}
    welfare = json.loads(explorer_store.read_artifact(artifacts['allocative_efficiency.json']))
    assert welfare['maximum_surplus_minor'] == 1040
    assert welfare['realized_surplus_minor'] == sum(t['realized_surplus_minor'] for t in welfare['trades'])
    assert 'allocative_efficiency.csv' in artifacts
    with TestClient(create_app(ExplorerService(explorer_store), TOKEN), base_url='http://127.0.0.1') as client:
        client.headers['Authorization'] = 'Bearer ' + TOKEN
        view = client.post('/api/v1/read-views', json={'run_ids': [run_id]}).json()['data']
        params = {'view': json.dumps(view)}
        metrics = client.get(f'/api/v1/runs/{run_id}/metrics', params=params).json()['data']
        ratio = next(m for m in metrics if m['metric_key'] == 'allocative_efficiency_percent')
        assert ratio['value_json'] == welfare['allocative_efficiency_percent']
        series = client.get(f'/api/v1/runs/{run_id}/metric-series', params={
            **params, 'metric_key': 'market.allocative_efficiency_percent'}).json()['data']
        assert series['availability'] == 'available'
        assert series['points'][0]['value'] == 0
        assert series['points'][-1]['value'] == welfare['allocative_efficiency_percent']
        assert all(p['event_id'] and p['source_run_id'] == run_id for p in series['points'])
        slices = client.get(f'/api/v1/runs/{run_id}/metric-series', params={
            **params, 'metric_key': 'market.allocative_efficiency_slice_percent'}).json()['data']
        assert slices['availability'] == 'available'
        assert slices['points'][0]['value'] is None and slices['points'][0]['missing_reason']
        assert len(slices['points']) == len(series['points'])
        assert all(p['event_id'] for p in slices['points'])
        for point in slices['points'][1:]:
            end = int(point['time_us'])
            start = end - 1_000_000
            prior = sum(t['realized_surplus_minor'] for t in welfare['trades'] if t['time_us'] < start)
            gain = sum(t['realized_surplus_minor'] for t in welfare['trades'] if start <= t['time_us'] < end)
            # This fixture has one buyer/seller: each fill consumes the next optimal pair.
            assert point['value'] == pytest.approx(100 * gain / (1040 - prior))
    replay = EngineReplay(explorer_store).replay(run_id)
    assert replay['replay_verified'] and replay['final_hash'] == result['final_hash']


def test_market_efficiency_visible_in_browser(browser_app, explorer_store):
    page, _, errors = browser_app
    result = EngineRuns(explorer_store).execute(load_config(EXAMPLE))
    page.get_by_label('Explorer access token').fill(TOKEN)
    page.get_by_role('button', name='Connect to workspace').click()
    expect(page.locator('#runs tr')).to_have_count(3)
    page.evaluate('id => window.quorum.openRun(id)', result['run_id'])
    expect(page.locator('#detail')).to_contain_text('Allocative efficiency')
    expect(page.locator('#detail')).to_contain_text('Maximum feasible gains')
    page.get_by_role("button", name="Charts", exact=True).click()
    page.locator('.run-charts').evaluate("root => root.dispatchEvent(new CustomEvent('quorum:range', {detail:{start_us:'0',end_us:'2000000'}}))")
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    for key in ('allocative_efficiency_percent', 'allocative_efficiency_slice_percent'):
        chart = page.locator(f'.chart-box[data-metric="market.{key}"]')
        expect(chart.locator('svg')).to_be_visible()
        expect(chart.locator('svg circle')).to_have_count(3)
    expect(page.get_by_role('heading', name='Allocative efficiency', exact=True)).to_be_visible()
    expect(page.get_by_role('heading', name='Allocative efficiency · last time slice', exact=True)).to_be_visible()
    for end, count in (('9000000', 9), ('2000000', 3), ('9000000', 9)):
        page.locator('.run-charts').evaluate("(root, end) => root.dispatchEvent(new CustomEvent('quorum:range', {detail:{start_us:'0',end_us:end}}))", end)
        for chart in page.locator('.efficiency-chart').all():
            expect(chart.locator('svg circle')).to_have_count(count)
    Path('data/ui-evidence').mkdir(parents=True, exist_ok=True)
    page.screenshot(path='data/ui-evidence/market-allocative-efficiency.png', full_page=True)
    page.set_viewport_size({'width':390, 'height':844})
    page.locator('.run-charts').screenshot(path='data/ui-evidence/market-allocative-efficiency-mobile.png')
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    assert errors == []
