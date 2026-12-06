from pathlib import Path

from playwright.sync_api import expect

from tests.test_ui_time_display import page as page
from tests.test_ui_time_display import renderer_bundle as renderer_bundle


def test_domain_panels_lazy_paged_keyboard_and_mobile(page):
    page.add_style_tag(content=Path('frontend/src/task-panels.css').read_text())
    page.add_style_tag(content=Path('frontend/src/event-detail.css').read_text())
    page.evaluate('''() => {
      const root=document.createElement('div');document.body.replaceChildren(root);
      window.requests=[];
      const panels=[{key:'lineage',label:'Submissions & lineage',viewer:'table',schema_version:1,artifact:'a.json'},
        {key:'code',label:'Code changes',viewer:'code-diff',schema_version:1,artifact:'b.json'},
        {key:'unknown',label:'Future viewer',viewer:'new-viewer',schema_version:1,artifact:'c.json'}];
      window.fetch=async url=>{requests.push(url);const index=url.includes('/code?')?1:url.includes('/unknown?')?2:0;
        const params=new URL('http://localhost'+url).searchParams;
        const offset=params.get('focus')==='version-28'?'25':params.get('offset');
        return {ok:true,json:async()=>({data:{panel:panels[index],artifact_id:'artifact',total:30,offset:Number(offset),
          rows:Array.from({length:offset==='25'?5:25},(_,i)=>({id:'version-'+(Number(offset)+i),title:'Version '+(Number(offset)+i),description:'Recorded proposal',
            status:'Not evaluated',parents:i===5?['version-28']:[],
            fields:{Author:'worker'},diff:'--- original\\n+++ proposed\\n+<script>safe text</script>',before:'old',after:'new'}))}})};};
      window.mountTaskPanels(root,{runId:'run',view:{run_ids:['run']},panels});
    }''')
    expect(page.locator('.task-result')).to_have_count(25)
    assert len(page.evaluate('requests')) == 1
    page.locator('.task-result>summary').nth(5).click()
    page.get_by_role('button', name='Open version-28').click()
    expect(page.locator('[data-record-id="version-28"]>summary')).to_be_focused()
    expect(page.locator('.task-result')).to_have_count(5)
    page.get_by_role('button', name='Previous entries').click()
    expect(page.locator('.task-result')).to_have_count(25)
    page.get_by_role('button', name='Next entries').click()
    expect(page.locator('.task-result')).to_have_count(5)
    page.get_by_role('button', name='Code changes', exact=True).click()
    expect(page.locator('.task-result')).to_have_count(25)
    summary = page.locator('.task-result>summary').first
    summary.focus()
    page.keyboard.press('Enter')
    page.locator('.task-result').first.get_by_text('Patch',exact=True).click()
    expect(page.locator('.event-evidence[open] pre').first).to_contain_text('<script>safe text</script>')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.get_by_role('button', name='Future viewer').click()
    expect(page.get_by_text('This viewer or evidence version is not supported.',exact=False)).to_be_visible()
    expect(page.get_by_role('button', name='Download complete evidence')).to_be_visible()


def test_panel_error_can_retry_without_leaving_view(page):
    page.evaluate('''() => {
      const root=document.createElement('div');document.body.replaceChildren(root);
      window.attempts=0;
      window.fetch=async()=>{if(++attempts===1)throw Error('Temporary read failure');
        return {ok:true,json:async()=>({data:{rows:[],total:0,offset:0,artifact_id:'artifact'}})};};
      window.mountTaskPanels(root,{runId:'run',view:{run_ids:['run']},panels:[
        {key:'results',label:'Results',viewer:'table',schema_version:1,artifact:'results.json'}]});
    }''')
    expect(page.get_by_role('alert')).to_contain_text('Temporary read failure')
    page.get_by_role('button', name='Retry evidence').click()
    expect(page.get_by_text('No entries were recorded for this panel.')).to_be_visible()
    expect(page.get_by_role('alert')).to_have_count(0)
    assert page.evaluate('attempts') == 2
