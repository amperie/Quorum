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
    expect(svg).to_contain_text('Step 1')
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
