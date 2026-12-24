from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_three_series_fork_marker_and_visibility(page):
    page.evaluate('''async()=>{
      const q=window.quorum,view={runs:{a:{},b:{},c:{}}};q.state.view=view;q.state.detailEpoch=1;
      q.state.context={limits:{max_points:500,max_page_size:100}};
      window.fetch=async url=>({ok:true,json:async()=>({data:url.includes('/views?')?{series:[{key:'metric',label:'Metric'}]}:
        url.includes('/metric-series?')?{availability:'available',definition:{units:'units',version:'1'},
          points:[{time_us:'0',value:1},{time_us:'20',value:url.includes('/a/')?2:url.includes('/b/')?3:4}],
          original_count:2,returned_count:2,method:'none'}:[],page:{next_cursor:null}})});
      const root=document.createElement('div');document.body.append(root);
      await window.mountComparisonInspection(root,['a','b','c'].map(id=>({id,name:id,horizon:'20',fork_time_us:'10'})),view,1);
    }''')
    page.get_by_role('button', name='Show recorded charts', exact=True).click()
    page.get_by_label('Chart series', exact=True).select_option('metric')
    expect(page.locator('.chart-box polyline')).to_have_count(3)
    expect(page.locator('[aria-label="Fork point"]')).to_have_count(1)
    colors = page.locator('.chart-box polyline').evaluate_all('(lines)=>lines.map(l=>l.getAttribute("stroke"))')
    assert len(set(colors)) == 3
    page.get_by_label('2. b', exact=True).uncheck()
    expect(page.locator('.chart-box polyline')).to_have_count(2)
    page.get_by_label('2. b', exact=True).check()
    expect(page.locator('.chart-box polyline')).to_have_count(3)
    assert page.locator('.chart-box polyline').evaluate_all('(lines)=>lines.map(l=>l.getAttribute("stroke"))') == colors
