"""The event rail and cards are one accessible view, with no metric plot."""
from pathlib import Path

from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_unified_rail_focus_evidence_redraw_and_mobile(page):
    page.add_style_tag(content=Path("frontend/src/unified-timeline.css").read_text())
    page.evaluate('''async () => {
      const q=window.quorum, view={runs:{demo:{}}};q.state.view=view;q.state.detailEpoch=1;
      q.state.page={};q.savePage=patch=>Object.assign(q.state.page,patch);window.requests=[];
      const rows=Array.from({length:50},(_,i)=>({id:String(i),source_run_id:'demo',
        sim_time_us:String(i),seq:i,commit_seq:i,type:'example.event',
        presentation:{title:`Recorded event ${i}`,category:'Decision',fields:{Reason:'Recorded explanation'}}}));
      window.fetch=async url=>{requests.push(url);return {ok:true,json:async()=>url.includes('/interactions/')?
        {data:{event:rows[0],events:[rows[0]],command:{},models:[],grouping_note:'Recorded transition'}}:
        {data:rows,page:{total_matches:50,total_events:50,snapshots:[],facets:{participant:[],category:[],space:[]}}}};};
      const root=document.createElement('section');root.id='unified-test';document.body.replaceChildren(root);
      root.style.cssText='max-width:850px;margin:12px;font:14px system-ui';
      window.selection={start_us:'0',end_us:'60',routine:false,axis_mode:'steps',
        decision_axis:{steps:['0','20','40'],groups:[{label:'Task round 1',start_us:'0',end_us:'29'},
          {label:'Task round 2',start_us:'30',end_us:'60'}]}};
      window.control=await window.mountActivity(root,{id:'demo',horizon:'60'},view,1,selection);
    }''')
    cards = page.locator(".unified-timeline > .activity-card")
    markers = page.locator(".timeline-event-marker")
    expect(cards).to_have_count(50)
    expect(markers).to_have_count(50)
    expect(page.locator(".timeline-map, .timeline-callout, .activity-feed svg")).to_have_count(0)
    expect(cards.first).to_contain_text("Step 1")
    expect(page.get_by_role("heading", name="Task round 2", exact=True)).to_be_visible()
    count = page.evaluate("requests.length")
    markers.first.focus()
    expect(cards.first).to_have_class("activity-card timeline-active")
    markers.first.press("Enter")
    summary = cards.first.locator(":scope > button:not(.timeline-event-marker)")
    expect(summary).to_be_focused()
    expect(page.locator(".activity-panel")).to_contain_text("Recorded transition")
    assert page.evaluate("requests.length") == count + 1
    page.get_by_role("button", name="Close detail", exact=True).click()
    expect(summary).to_be_focused()
    before = page.evaluate("requests.length")
    page.evaluate("async () => {selection.axis_mode='time';await control.filter(selection);}")
    expect(markers).to_have_count(50)
    expect(cards.first).to_contain_text("0 µs")
    markers.nth(1).focus()
    expect(page.locator(".timeline-active")).to_have_count(1)
    assert page.evaluate("requests.length") == before
    page.set_viewport_size({"width": 390, "height": 844})
    markers.first.focus()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert markers.first.evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth}")
    Path("data/unified-timeline").mkdir(parents=True, exist_ok=True)
    page.screenshot(path="data/unified-timeline/mobile.png")
