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
        volume = next(m for m in metrics if m['metric_key'] == 'executed_volume_efficiency_percent')
        assert volume['value_json'] == welfare['executed_volume_efficiency_percent']
        cycles = client.get(f'/api/v1/runs/{run_id}/metric-series', params={
            **params, 'metric_key': 'market.surplus_per_cycle_minor'}).json()['data']
        assert cycles['availability'] == 'available'
        assert sum(p['value'] for p in cycles['points']) == welfare['realized_surplus_minor']
        listed = client.get('/api/v1/runs', params={'metric_keys': 'allocative_efficiency_percent'}).json()['data']
        listed_run = next(r for r in listed if r['id'] == run_id)
        assert listed_run['summary_metrics'][0]['value_json'] == ratio['value_json']
        hierarchy = client.get(f"/api/v1/experiments/{listed_run['experiment_id']}/navigation").json()['data']
        assert hierarchy['runs'][0]['summary_metrics'][0]['value_json'] == ratio['value_json']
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
    page.locator('#all-runs').click()
    expect(page.locator('#runs tr')).to_have_count(3)
    metric = next(m for m in explorer_store.read_metrics(result['run_id'])
                  if m['metric_key'] == 'allocative_efficiency_percent')
    expected = page.evaluate("value => value.toLocaleString('en-US',{maximumFractionDigits:2})", metric['value_json'])
    expect(page.locator('#runs .run-efficiency')).to_have_count(1)
    expect(page.locator('#runs .run-efficiency')).to_have_text(f'Allocative efficiency: {expected}%')
    page.evaluate('id => window.quorum.openRun(id)', result['run_id'])
    expect(page.locator('#detail')).to_contain_text('Allocative efficiency')
    expect(page.locator('#detail')).to_contain_text('Maximum allocation gains')
    page.get_by_role("button", name="Timeline & decisions", exact=True).click()
    page.get_by_text("Trade efficiency and missed opportunities", exact=True).click()
    page.locator(".task-result summary").filter(has_text="Run totals").click()
    expect(page.get_by_text("Attainable surplus left at close (minor units)")).to_be_visible()
    page.locator(".task-result summary").filter(has_text="bought").first.click()
    expect(page.get_by_text("Efficiency contribution (percentage points)").first).to_be_visible()
    expect(page.get_by_text("Seller\u2019s stated reason").first).to_be_visible()
    page.get_by_role("button", name="Overview", exact=True).click()
    page.locator('.overview-bins button').first.hover()
    expect(page.get_by_role('tooltip')).to_contain_text('X · Time:')
    expect(page.get_by_role('tooltip')).to_contain_text('Y · Count:')
    page.get_by_role("button", name="Charts", exact=True).click()
    page.locator('.run-charts').evaluate("root => root.dispatchEvent(new CustomEvent('quorum:range', {detail:{start_us:'0',end_us:'2000000'}}))")
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    for key, count in (('allocative_efficiency_percent', 3), ('surplus_per_cycle_minor', 2)):
        chart = page.locator(f'.chart-box[data-metric="market.{key}"]')
        expect(chart.locator('svg')).to_be_visible()
        expect(chart.locator('svg circle')).to_have_count(count)
    point = page.locator('.chart-box[data-metric="market.allocative_efficiency_percent"] circle').first
    point.hover()
    expect(page.get_by_role('tooltip')).to_contain_text('Series: Allocative efficiency')
    expect(page.get_by_role('tooltip')).to_contain_text('X · Round:')
    expect(page.get_by_role('tooltip')).to_contain_text('Y · Value: 0 %')
    point.focus()
    point.press('Escape')
    expect(page.get_by_role('tooltip')).not_to_be_visible()
    expect(page.get_by_role('heading', name='Allocative efficiency', exact=True)).to_be_visible()
    expect(page.get_by_role('heading', name='Surplus per trading cycle', exact=True)).to_be_visible()
    for end, count in (('9000000', 9), ('2000000', 3), ('9000000', 9)):
        page.locator('.run-charts').evaluate("(root, end) => root.dispatchEvent(new CustomEvent('quorum:range', {detail:{start_us:'0',end_us:end}}))", end)
        expect(page.locator('.chart-box[data-metric="market.allocative_efficiency_percent"] svg circle')).to_have_count(count)
        expect(page.locator('.chart-box[data-metric="market.surplus_per_cycle_minor"] svg circle')).to_have_count(2 if end == '2000000' else 9)
    Path('data/ui-evidence').mkdir(parents=True, exist_ok=True)
    page.screenshot(path='data/ui-evidence/market-allocative-efficiency.png', full_page=True)
    page.set_viewport_size({'width':390, 'height':844})
    page.locator('.run-charts').screenshot(path='data/ui-evidence/market-allocative-efficiency-mobile.png')
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    assert errors == []
