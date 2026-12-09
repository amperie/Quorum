"""Display rounding must not alter stored values or timestamp selection."""
import subprocess
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture(scope='session')
def renderer_bundle():
    import shutil
    subprocess.run([shutil.which('npm'), 'run', 'test:browser-assets'], cwd='frontend', check=True)
    return Path('data/ui-tests/harness.js').read_text(encoding='utf-8')


@pytest.fixture
def page(renderer_bundle):
    html = Path('tests/fixtures/evidence.html').read_text(encoding='utf-8')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_content(html)
        page.add_style_tag(content=Path('frontend/src/evidence.css').read_text(encoding='utf-8'))
        page.add_script_tag(content=renderer_bundle)
        yield page
        browser.close()


def test_numeric_labels_round_but_raw_evidence_keeps_precision(page):
    result = page.evaluate('''async () => {
      const q=window.quorum;q.state.detailEpoch=1;q.state.metricDefinitions=new Map([
        ['efficiency',{units:'%',direction:'neutral'}]]);
      const metric={definition_id:'efficiency',metric_key:'executed_volume_efficiency_percent',
        value_json:23.969949,source_commit_seq:1};
      await q.renderMetrics([metric],1);
      const raw=q.evidenceDetails('Raw measurement',metric.value_json);document.body.append(raw);raw.open=true;
      return {metric:document.querySelector('#metrics strong').textContent,
        comparison:q.node('td',-7.416309).textContent,original:metric.value_json};
    }''')
    assert result == {'metric': '23.97', 'comparison': '-7.42', 'original': 23.969949}
    expect(page.locator('details[open] pre')).to_have_text('23.969949')


def test_time_text_zero_scientific_notation_and_exact_inputs(page):
    result = page.evaluate('''() => {
      const q=window.quorum, event={sim_time_us:'1',type:'measurement',presentation:{title:'Timing',
        fields:{Latency:'1e-06 seconds',Range:'1e-06–2e-06 seconds'},items:['Delay: 0.000001 seconds']}};
      const original=JSON.stringify(event), summary=q.eventSummary(event);
      document.body.append(summary);
      return {labels:[q.seconds('1'),q.formatTimeNumber(-0.000001),q.formatTimeNumber(1e21),
        q.formatTimeNumber(0.049),q.formatTimeNumber(0.05),q.formatTimeNumber(1.25)],
        text:summary.textContent, unchanged:JSON.stringify(event)===original,
        exact:q.timeValue('1'),roundtrip:String(q.timeMicros(q.timeValue('9007199254740993'))),
        raw:q.node('pre','1e-06 seconds').textContent,other:q.node('p','1e-06 USD').textContent};
    }''')
    assert result['labels'] == ['1 \u00b5s','0','1000000000000000000000.0','0','0.1','1.3']
    assert '1e-06' not in result['text'] and '0–0 seconds' in result['text']
    assert result['unchanged'] and result['exact'] == '0.000001'
    assert result['roundtrip'] == '9007199254740993'
    assert result['raw'] == '1e-06 seconds' and result['other'] == '1e-06 USD'


def test_time_chart_rounds_labels_but_uses_exact_value_and_timestamp(page):
    page.evaluate('''async () => {
      const q=window.quorum,view={run_ids:['test']};q.state.view=view;q.state.detailEpoch=1;
      q.state.context={limits:{max_points:500,max_page_size:100}};
      window.requested=[];
      window.fetch=async url=>{window.requested.push(url);return {ok:true,json:async()=>({data:
        url.includes('/views?')?{series:[{key:'latency',label:'Latency'}]}:
        {availability:'available',definition:{units:'seconds',version:'1'},
         points:[{time_us:'1',value:0.000001}],original_count:1,returned_count:1,method:'none'}})}};
      const root=document.createElement('div');document.body.append(root);
      await window.mountRunCharts(root,{id:'test',name:'Test',horizon:'1000000'},view,1,time=>{window.picked=time;});
    }''')
    page.get_by_role('button',name='Show recorded charts',exact=True).click()
    page.get_by_label('Chart series',exact=True).select_option('latency')
    expect(page.locator('.chart-box circle')).to_have_count(1)
    page.locator('.chart-box circle').click()
    expect(page.locator('.metric-explanation')).to_contain_text('recorded 0 seconds: 0 seconds')
    assert page.evaluate('window.picked') == '1'
    assert 'start_us=1&end_us=1' in page.evaluate('window.requested.at(-1)')
    assert 'e-' not in page.locator('.chart-box').inner_text()
    assert 'e-' not in page.locator('.chart-box circle').get_attribute('aria-label')


def test_volume_chart_displays_trades_and_distinguishes_empty_range(page):
    from quorum.packs.market.presentation import series_points
    from tests.test_market_volume_display import snapshot

    points = series_points(snapshot([(17000000, 'BETA', 2)]), 'market.volume:BETA')
    page.evaluate('''async points => {
      const q=window.quorum,view={run_ids:['test']};q.state.view=view;q.state.detailEpoch=1;
      q.state.context={limits:{max_points:500,max_page_size:100}};
      window.fetch=async url=>({ok:true,json:async()=>({data:url.includes('/views?')?
        {series:[{key:'market.volume:BETA',label:'BETA · volume'}]}:
        {availability:'available',definition:{units:'shares',version:'2'},
         points:window.emptyRange?[]:points,original_count:points.length,
         returned_count:points.length,method:'none'}})});
      const root=document.createElement('div');document.body.append(root);
      window.volumeChart=root;
      await window.mountRunCharts(root,{id:'test',name:'Test',horizon:'20000000'},view,1,()=>{});
    }''', points)
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    page.get_by_label('Chart series', exact=True).select_option('market.volume:BETA')
    select_range = "window.volumeChart.dispatchEvent(new CustomEvent('quorum:range', {detail:{start_us:'17000000',end_us:'17000000'}}))"
    page.evaluate(select_range)
    expect(page.locator('.chart-box circle')).to_have_count(1)
    expect(page.locator('.chart-box circle')).to_have_attribute('aria-label', 'Test · 17.0 seconds · 2 shares')
    page.locator('.chart-box circle').click()
    expect(page.locator('.metric-explanation')).to_contain_text('recorded 17.0 seconds: 2 shares')
    page.evaluate('window.emptyRange=true')
    page.evaluate(select_range.replace('17000000', '18000000'))
    expect(page.locator('.metric-explanation')).to_contain_text('No recorded points in this time range.')
    expect(page.locator('.chart-box circle')).to_have_count(0)


def test_featured_charts_load_once_and_reuse_same_range(page):
    page.evaluate("""async () => {
      const q=window.quorum,view={run_ids:['test']};q.state.view=view;q.state.detailEpoch=1;
      q.state.context={limits:{max_points:500,max_page_size:100}};
      window.chartRequests=[];
      window.fetch=async url=>{window.chartRequests.push(url);return {ok:true,json:async()=>({data:
        url.includes('/views?')?{series:[{key:'cumulative',label:'Cumulative'},{key:'slice',label:'Slice'}],featured_series:['cumulative','slice']}:
        {availability:'available',definition:{units:'%',version:'1'},points:[{time_us:'1',value:4}],original_count:1,returned_count:1,method:'none'}})}};
      const root=document.createElement('div');root.id='charts';document.body.append(root);
      await window.mountRunCharts(root,{id:'test',name:'Test',horizon:'1000000'},view,1,()=>{});
    }""")
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    expect(page.locator('.featured-chart circle')).to_have_count(2)
    assert page.evaluate("chartRequests.filter(url=>url.includes('metric-series')).length") == 2
    page.locator('#charts').evaluate("root=>root.dispatchEvent(new CustomEvent('quorum:range',{detail:{start_us:'0',end_us:'1000000'}}))")
    expect(page.locator('.featured-chart circle')).to_have_count(2)
    assert page.evaluate("chartRequests.filter(url=>url.includes('metric-series')).length") == 2
