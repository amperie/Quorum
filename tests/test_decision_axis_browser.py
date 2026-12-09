"""Display axes must not change evidence queries or recorded values."""
from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_chart_toggle_uses_recorded_steps_and_keeps_exact_selection(page):
    page.evaluate('''async () => {
      const q=window.quorum,view={runs:{test:{}}};q.state.view=view;q.state.detailEpoch=1;
      q.state.context={limits:{max_points:500,max_page_size:100}};window.requests=[];
      window.fetch=async url=>{requests.push(url);return {ok:true,json:async()=>({data:
        url.includes('/views?')?{series:[{key:'score',label:'Score'}]}:
        url.includes('/agent-state-history?')?[]:
        {availability:'available',definition:{units:'points',label:'Score',version:'1'},
         points:[{time_us:'100',value:1},{time_us:'110',value:2},{time_us:'150',value:3}],
         original_count:3,returned_count:3,method:'none'}})}};
      const root=document.createElement('div');root.id='axis-chart';document.body.replaceChildren(root);
      window.axisData={steps:['100','110','150'],groups:[]};
      await window.mountRunCharts(root,{id:'test',name:'Test',horizon:'200',
        axis_mode:'steps',decision_axis:axisData},view,1,time=>{window.picked=time;});
    }''')
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    page.get_by_label('Chart series', exact=True).select_option('score')
    svg = page.locator('#axis-chart svg')
    expect(svg).to_contain_text('Round 1')
    points = svg.locator('circle')
    expect(points).to_have_count(3)
    positions = points.evaluate_all('nodes=>nodes.map(n=>Number(n.getAttribute("cx")))')
    assert positions[1] - positions[0] == positions[2] - positions[1]
    points.nth(1).press('Enter')
    page.wait_for_function("window.picked === '110'")
    expect(svg.locator('.time-marker')).to_have_attribute('x1', str(int(positions[1])))
    before = page.evaluate("requests.filter(url=>url.includes('/metric-series?')).length")
    page.evaluate('''document.querySelector('#axis-chart').dispatchEvent(new CustomEvent('quorum:range',
      {detail:{start_us:'0',end_us:'200',axis_mode:'time',decision_axis:axisData}}))''')
    expect(svg).to_contain_text('100 µs')
    positions = points.evaluate_all('nodes=>nodes.map(n=>Number(n.getAttribute("cx")))')
    assert positions[1] - positions[0] < positions[2] - positions[1]
    assert page.evaluate("requests.filter(url=>url.includes('/metric-series?')).length") == before


def test_experiment_rounds_align_different_clocks_and_toggle_without_refetch(page):
    page.evaluate("""async () => {
      const q=window.quorum;q.state.context={limits:{max_points:200}};q.state.page={};q.savePage=update=>Object.assign(q.state.page,update);window.requests=[];
      const series=[10,100].map((interval,i)=>({run_id:`r${i}`,name:`Run ${i}`,seed:i,arm:'base',status:'completed',
        availability:'available',group:'same',horizon:String(interval*3),decision_axis:{steps:[0,interval,2*interval].map(String)},
        definition:{units:'points'},method:'none',original_count:3,returned_count:3,
        points:[0,1,2].map(j=>({time_us:String(interval*j),value:j}))}));
      window.fetch=async url=>{requests.push(url);return {ok:true,json:async()=>({data:url.includes('metric_key=')?{series}:
        {run_count:2,metrics:[{key:'score',label:'Score'}]}})}};
      const root=document.createElement('div');document.body.replaceChildren(root);
      await window.mountExperimentCharts(root,'study',()=>true);
    }""")
    chart = page.locator('svg')
    expect(chart).to_contain_text('Round 1')
    expect(chart).to_contain_text('Round 3')
    def positions(run):
        return page.locator(f'svg circle[data-run-id="{run}"]').evaluate_all('nodes=>nodes.map(n=>n.getAttribute("cx"))')
    assert positions('r0') == positions('r1')
    before = page.evaluate('requests.length')
    page.get_by_label('Experiment chart axis').select_option('time')
    assert positions('r0') != positions('r1')
    page.get_by_label('Experiment chart axis').select_option('steps')
    assert positions('r0') == positions('r1')
    assert page.evaluate('requests.length') == before


def test_comparison_round_window_uses_each_runs_own_boundaries(page):
    page.evaluate("""async () => {
      const q=window.quorum,view={runs:{a:{},b:{}}};q.state.view=view;q.state.detailEpoch=1;
      q.state.context={limits:{max_points:500,max_page_size:100}};window.requests=[];
      window.fetch=async url=>{requests.push(url);const interval=url.includes('/a/')?10:100;
        const data=url.includes('/views?')?{series:[{key:'score',label:'Score'}],decision_axis:{steps:[0,interval,interval*2].map(String)}}:
          url.includes('/metric-series?')?{availability:'available',definition:{units:'points',version:'1'},
            points:[0,1,2].map(j=>({time_us:String(interval*j),value:j})),original_count:3,returned_count:3,method:'none'}:[];
        return {ok:true,json:async()=>({data,page:{next_cursor:null}})};};
      const root=document.createElement('div');document.body.replaceChildren(root);
      await window.mountComparisonInspection(root,[{id:'a',name:'A',horizon:'30'},{id:'b',name:'B',horizon:'300'}],view,1);
    }""")
    page.get_by_role('button', name='Show recorded charts').click()
    page.get_by_label('Chart series', exact=True).select_option('score')
    expect(page.locator('.chart-box svg')).to_contain_text('Round 3')
    page.get_by_label('Chart from · round').fill('2')
    page.get_by_label('Chart through · round').fill('2')
    page.get_by_role('button', name='Apply chart range').click()
    page.wait_for_function("requests.some(u=>u.includes('/b/metric-series?')&&u.includes('start_us=100&end_us=199'))")
    assert page.evaluate("requests.some(u=>u.includes('/a/metric-series?')&&u.includes('start_us=10&end_us=19'))")


def test_experiment_timeline_round_controls_keep_timestamp_queries(page):
    page.evaluate("""async () => {
      const q=window.quorum;q.state.context={limits:{max_page_size:100}};window.requests=[];
      const view={runs:{a:{}}};
      window.fetch=async (url,options)=>{requests.push({url,body:options?.body});
        const data=url.includes('/views?')?{decision_axis:{steps:['0','10','20']}}:
          url.includes('/run-activity')?{bins:[],total:0}:[];
        return {ok:true,json:async()=>({data,page:{next_cursor:null}})};};
      const root=document.createElement('div');document.body.replaceChildren(root);
      await window.mountStoryTimeline(root,[{id:'a',name:'A',horizon:'30'}],view,()=>true,[]);
    }""")
    expect(page.get_by_label('Experiment timeline axis')).to_have_value('steps')
    expect(page.get_by_label('Timeline start (round)')).to_be_visible()
    page.get_by_label('Timeline start (round)').fill('2')
    page.get_by_label('Timeline end (round)').fill('2')
    page.get_by_role('button', name='Apply timeline window').click()
    page.wait_for_function("requests.some(r=>r.body&&JSON.parse(r.body).start_us==='10'&&JSON.parse(r.body).end_us==='19')")
    page.get_by_label('Experiment timeline axis').select_option('time')
    expect(page.get_by_label('Timeline start (seconds)')).to_have_value('0.00001')
