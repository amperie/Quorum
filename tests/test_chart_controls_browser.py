from pathlib import Path

from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_eight_run_chart_controls_preserve_selection_and_fit_mobile(page):
    page.set_viewport_size({"width": 1440, "height": 900})
    page.add_style_tag(content=Path("frontend/src/workspace.css").read_text())
    page.evaluate('''async () => {
      window.quorum.state.context={limits:{max_points:200}};
      window.quorum.savePage=update=>{window.quorum.state.page={...window.quorum.state.page,...update};};
      const series=Array.from({length:8},(_,i)=>({run_id:`run-${i}`,name:`seed${42+i}-baseline`,
        seed:42+i,arm:'baseline',status:'completed',availability:'available',group:'percent',
        definition:{units:'%'},points:Array.from({length:20},(_,j)=>({time_us:String(j*1000000),round_index:j*5,value:j*(i+1)/3}))}));
      window.fetch=async url=>({ok:true,json:async()=>({data:url.includes('metric_key=')?{series}:
        {run_count:8,metrics:[{key:'efficiency',label:'Allocative efficiency'},{key:'other',label:'Other metric'}]}})});
      const root=document.createElement('section');root.id='story';root.className='story-card';
      root.style.margin='20px';root.style.padding='24px';document.body.replaceChildren(root);
      await window.mountExperimentCharts(root,'study',()=>true);
    }''')
    legend = page.get_by_role("complementary", name="Chart run visibility")
    expect(legend).to_contain_text("8 of 8 shown")
    expect(legend).to_contain_text("baseline · seed 42")
    expect(page.get_by_role("heading", name="baseline · 8 runs", exact=True)).to_be_visible()
    expect(page.locator(".chart-run-labels")).to_contain_text("baseline · seed 42 · run-0")
    expect(page.locator('svg')).to_contain_text("Round 96")
    page.get_by_label("Experiment chart axis", exact=True).select_option("time")
    expect(page.locator('svg')).not_to_contain_text("Round 96")
    page.get_by_label("Experiment chart axis", exact=True).select_option("steps")
    expect(page.locator('svg')).to_contain_text("Round 96")
    legend.get_by_role("checkbox").first.uncheck()
    expect(legend).to_contain_text("7 of 8 shown")
    expect(page.get_by_role("heading", name="baseline · 7 runs", exact=True)).to_be_visible()
    expect(page.locator(".chart-run-labels")).not_to_contain_text("seed 42")
    assert page.locator('svg [data-run-id="run-0"]').count() == 0
    page.get_by_label("Find chart runs").fill("seed45")
    expect(legend.get_by_role("checkbox")).to_have_count(1)
    expect(legend).to_contain_text("7 of 8 shown")
    page.get_by_label("Experiment metric", exact=True).select_option("other")
    expect(legend).to_contain_text("7 of 8 shown")
    page.get_by_label("Find chart runs").fill("")
    expect(legend.get_by_role("checkbox").first).not_to_be_checked()
    legend.get_by_role("button", name="Hide all", exact=True).click()
    expect(page.get_by_text("No runs selected.", exact=False)).to_be_visible()
    legend.get_by_role("button", name="Show all", exact=True).click()
    expect(legend).to_contain_text("8 of 8 shown")
    Path("data/ui-evidence").mkdir(parents=True, exist_ok=True)
    page.locator("#story").screenshot(path="data/ui-evidence/chart-controls-desktop.png")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#story").screenshot(path="data/ui-evidence/chart-controls-mobile.png")
