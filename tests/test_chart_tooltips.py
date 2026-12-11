
import pytest
from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_chart_hover_focus_missing_values_and_exact_selection(page):
    page.evaluate('''async () => {
      const q=window.quorum,view={run_ids:['test']};q.state.view=view;q.state.detailEpoch=1;
      q.state.context={limits:{max_points:500,max_page_size:100}};window.requests=[];
      const points=[{time_us:'1000001',value:25.123456789,expected_low:0,expected_high:20.987654321,status:'outside',explanation:'Recorded outcome.'},
        {time_us:'2000000',value:null,status:'missing',missing_reason:'No observation.'},
        {time_us:'3000000',value:10}];
      window.fetch=async url=>{window.requests.push(url);return {ok:true,json:async()=>({data:
        url.includes('/views?')?{series:[{key:'test',label:'Test series'}]}:
        {availability:'available',definition:{units:'%',version:'1'},points,original_count:3,returned_count:3,method:'none'}})}};
      const root=document.createElement('div');document.body.append(root);
      await window.mountRunCharts(root,{id:'test',name:'Run A',horizon:'3000000'},view,1,t=>window.picked=t);
    }''')
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    page.get_by_label('Chart series', exact=True).select_option('test')
    dots = page.locator('.chart-box circle')
    expect(dots).to_have_count(3)
    before = page.evaluate('window.requests.length')
    dots.first.hover()
    tooltip = page.get_by_role('tooltip')
    expect(tooltip).to_be_visible()
    for text in ('Series: Test series', 'Run: Run A', 'X · Time: 1.0 seconds',
                 'Y · Value: 25.12 %', 'Expected: 0 % – 20.99 %', 'outside', 'Recorded outcome.'):
        expect(tooltip).to_contain_text(text)
    assert page.evaluate('window.requests.length') == before
    page.keyboard.press('Escape')
    expect(tooltip).not_to_be_visible()
    dots.first.focus()
    dots.first.press('Escape')
    expect(tooltip).not_to_be_visible()
    dots.nth(1).focus()
    expect(tooltip).to_contain_text('Missing measurement')
    expect(tooltip).to_contain_text('No observation.')
    dots.first.focus()
    dots.first.press('Enter')
    assert page.evaluate('window.picked') == '1000001'
    assert 'start_us=1000001&end_us=1000001' in page.evaluate('window.requests.at(-1)')
    page.set_viewport_size({'width': 320, 'height': 800})
    dots.first.hover()
    assert tooltip.evaluate('e => {const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight;}')


@pytest.mark.parametrize(('value', 'status', 'count', 'expected'), [
    (43.125, 'completed', 1, '43.13%'), (0, 'completed', 1, '0%'),
    (None, 'completed', 1, 'Unavailable'), (10, 'running', 1, 'Pending'),
    (10, 'failed', 1, 'Unavailable'), (10, 'completed', 2, 'Unavailable'),
])
def test_market_efficiency_badge_uses_unique_final_whole_run_metric(page, value, status, count, expected):
    result = page.evaluate('''({value,status,count}) => {
      const metric={metric_key:'allocative_efficiency_percent',value_json:value,source_commit_seq:'4'};
      const run={scenario:'external',headline_metric:{key:'allocative_efficiency_percent',label:'Score',units:'%',description:'Recorded score'},status,last_commit_seq:'4',summary_metrics:Array(count).fill(metric)};
      return {text:window.quorum.runEfficiency(run).textContent,
        other:window.quorum.runEfficiency({...run,headline_metric:null}),
        stale:window.quorum.runEfficiency({...run,last_commit_seq:'5'}).textContent,
        slice:window.quorum.runEfficiency({...run,summary_metrics:[{...metric,scope_json:{round:1}}]}).textContent};
    }''', {'value': value, 'status': status, 'count': count})
    assert expected in result['text']
    assert result['other'] is None
    if status == 'completed':
        assert 'Unavailable' in result['stale'] and 'Unavailable' in result['slice']


def test_experiment_outcome_tooltip_names_both_axes_and_sample_size(page):
    page.evaluate('''async () => {
      window.fetch=async()=>({ok:true,json:async()=>({data:{runs:3,seeds:3,note:'Recorded outcomes.',default_metric:'efficiency',pairs:[{metric:'efficiency',treatment:'other',baseline:'baseline',n:3,mean_difference:1}],
        metrics:[{key:'samples',label:'Samples',units:'samples',scope:'Full run'},{key:'efficiency',label:'Efficiency',units:'%',scope:'Full run'}],
        arms:[{arm:'baseline',runs:3,seeds:3,statuses:{completed:3},missing_seeds:0,examples:[],
          metrics:{efficiency:{n:3,missing_or_duplicate:0,mean:50,min:25,max:75,sd:25}}}]}})});
      const root=document.createElement('div');document.body.append(root);
      await window.mountExperimentOverview(root,'study',()=>true);
    }''')
    expect(page.get_by_label('Compare outcome', exact=True)).to_be_hidden()
    page.get_by_role('heading', name='Across all recorded repetitions').click()
    expect(page.get_by_label('Compare outcome', exact=True)).to_have_value('efficiency')
    expect(page.get_by_text('other minus baseline', exact=False)).to_have_count(0)
    point = page.locator('svg circle')
    point.hover()
    expect(page.get_by_role('tooltip')).to_contain_text('Series: Efficiency')
    expect(page.get_by_role('tooltip')).to_contain_text('X · Mean: 50 %')
    expect(page.get_by_role('tooltip')).to_contain_text('Y · Arm: baseline')
    expect(page.get_by_role('tooltip')).to_contain_text('Usable runs: 3')
    point.focus()
    point.press('Escape')
    expect(page.get_by_role('tooltip')).not_to_be_visible()
