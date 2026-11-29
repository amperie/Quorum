from pathlib import Path

from playwright.sync_api import expect

from tests.test_ui_time_display import page as page


def test_large_study_navigation_keeps_run_details_accessible(page):
    page.add_script_tag(content=Path('src/quorum/web/static/navigation.js').read_text(encoding='utf-8'))
    page.evaluate('''async () => {
      const q=window.quorum;q.state.active='run';q.state.detailEpoch=1;
      window.fetch=async url=>url.endsWith('/navigation')?
        {ok:false,status:400,json:async()=>({error:{message:'Hierarchy is limited to 1000 runs'}})}:
        {ok:true,json:async()=>({data:{id:'study',name:'Large study',config_json:{description:'Study purpose.'}}})};
      await window.mountRunNavigation({id:'run',experiment_id:'study',arm:'reference',name:'Run 1',
        continuation_seed:'1',config_json:{description:'Run purpose.'}},1);
    }''')
    expect(page.locator('#breadcrumbs')).to_contain_text('Large study')
    expect(page.locator('#run-hierarchy')).to_contain_text('Run purpose.')
    expect(page.locator('#run-hierarchy')).to_contain_text('Use All runs and filters')
    expect(page.get_by_label('Switch run', exact=True)).to_have_count(0)


def test_hierarchy_size_error_replaces_loading_message(page):
    page.add_script_tag(content=Path('src/quorum/web/static/navigation.js').read_text(encoding='utf-8'))
    page.evaluate('''async () => {
      const q=window.quorum;q.state.context={limits:{max_page_size:100}};
      history.replaceState=()=>{};
      window.fetch=async url=>url.endsWith('/navigation')?
        {ok:false,status:400,json:async()=>({error:{message:'Hierarchy is limited to 1000 runs; use All runs and filters'}})}:
        {ok:true,json:async()=>({data:[],page:{next_cursor:null},meta:{revision:1}})};
      await window.openExperiment('study');
    }''')
    expect(page.locator('#navigation')).to_contain_text('use All runs and filters')
    expect(page.locator('#navigation')).not_to_contain_text('Loading arms')
