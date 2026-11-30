from playwright.sync_api import expect

from quorum.core.config import load_config
from quorum.services.engine_runs import EngineRuns
from tests.market.test_efficiency_outputs import EXAMPLE
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_recorded_full_run_activity_in_browser(browser_app, explorer_store):
    page, _, errors = browser_app
    login(page)
    result = EngineRuns(explorer_store).execute(load_config(EXAMPLE))
    assert result['status'] == 'completed'
    expect(page.locator('#workspace')).to_be_visible()
    page.evaluate('''async id => {
      const q=window.quorum;
      const view=(await q.api('/read-views',{method:'POST',body:JSON.stringify({run_ids:[id]})})).data;
      const run=(await q.api(`/runs/${id}?${q.query({view})}`)).data;
      const root=document.createElement('section');root.id='activity-e2e';document.body.append(root);
      await window.mountStoryTimeline(root,[run],view,()=>true,[]);
    }''', result['run_id'])
    root = page.locator('#activity-e2e')
    expect(root.locator('svg rect').last).to_be_visible()
    assert root.locator('svg rect').last.evaluate('el=>Number(el.getAttribute("x"))') > 600
    root.get_by_label('Show routine events', exact=True).check()
    expect(root.locator('svg circle')).to_have_count(50)
    root.locator('summary').click()
    root.get_by_role('button', name='Load more event details').click()
    expect(root.locator('svg circle')).to_have_count(100)
    root.locator('svg rect').last.click()
    expect(root.get_by_label('Timeline start (seconds)', exact=True)).not_to_have_value('0')
    expect(root.locator('svg circle').first).to_be_visible()
    assert not errors
