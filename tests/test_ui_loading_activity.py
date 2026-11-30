
from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_full_window_activity_survives_pagination_and_zooms(page):
    page.evaluate('''async () => {
      const q=window.quorum;q.state.context={limits:{max_page_size:100}};
      const event=(id,time)=>({id,source_run_id:'run',type:'trade',sim_time_us:time,seq:id});
      window.activityRequests=[];
      window.fetch=async(url,options)=>({ok:true,json:async()=>{
        if(url.includes('/lineage'))return {data:[]};
        if(url.includes('/run-activity')){
          window.activityRequests.push(JSON.parse(options.body));
          return {data:{total:101,bins:[{start_us:0,end_us:49999999,count:100},{start_us:50000000,end_us:100000000,count:1}]}};
        }
        return {data:url.includes('cursor=next')?[event('later',90000000)]:[event('first',0)],
                page:{next_cursor:url.includes('cursor=next')?null:'next'}};
      }});
      const root=document.createElement('div');root.id='test-timeline';document.body.append(root);
      await window.mountStoryTimeline(root,[{id:'run',name:'Example',horizon:100000000}],{runs:{run:{}}},()=>true,[]);
    }''')
    root = page.locator('#test-timeline')
    expect(root.locator('svg rect')).to_have_count(2)
    expect(root.locator('svg')).to_contain_text('101 matching events across this window')
    expect(root.locator('svg circle')).to_have_count(1)
    root.locator('summary').click()
    root.get_by_role('button', name='Load more event details').click()
    expect(root.locator('svg circle')).to_have_count(2)
    expect(root.locator('svg rect')).to_have_count(2)
    root.locator('svg rect').last.focus()
    root.locator('svg rect').last.press('Enter')
    expect(root.get_by_label('Timeline start (seconds)')).to_have_value('50')
    assert page.evaluate('window.activityRequests.at(-1).start_us') == '50000000'
    root.get_by_role('button', name='Full run', exact=True).click()
    expect(root.get_by_label('Timeline start (seconds)')).to_have_value('0')
    expect(root.get_by_label('Timeline end (seconds)')).to_have_value('100')
