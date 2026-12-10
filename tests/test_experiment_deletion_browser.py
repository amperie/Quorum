import pytest
from playwright.sync_api import expect

from quorum.storage.errors import NotFound
from quorum.storage.models import Experiment, Run
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_deletion_failure_reason_and_preview_retry(browser_app, explorer_store, monkeypatch):
    from quorum.storage.errors import Unavailable
    page, manifest, errors = browser_app
    login(page)
    name = explorer_store.get_experiment(manifest['experiment_id'])['name']
    page.locator('header').get_by_role('button', name='Experiments', exact=True).click()
    page.get_by_role('button', name='Delete experiment ' + name, exact=True).click()
    dialog = page.locator('#experiment-delete-dialog')
    confirm = dialog.get_by_role('button', name='Delete experiments permanently', exact=True)
    expect(confirm).to_be_enabled()
    original = explorer_store.delete
    def fail(*args, **kwargs):
        raise Unavailable('Database operation timed out; refresh and retry.')
    monkeypatch.setattr(explorer_store, 'delete', fail)
    confirm.click()
    expect(dialog).to_contain_text('Database operation timed out; refresh and retry.')
    expect(confirm).to_be_disabled()
    assert explorer_store.get_experiment(manifest['experiment_id'])
    monkeypatch.setattr(explorer_store, 'delete', original)
    dialog.get_by_role('button', name='Refresh deletion preview', exact=True).click()
    expect(confirm).to_be_enabled()
    confirm.click()
    expect(dialog).to_have_count(0)
    page.wait_for_function("async () => (await window.quorum.api('/deletions')).data.every(job => job.state === 'succeeded')")
    expect(page.locator('#deletion-progress')).to_have_count(0)
    assert errors == []


def test_bulk_experiment_checkboxes_paging_cancel_delete_and_reload(browser_app, explorer_store):
    page, manifest, errors = browser_app
    login(page)
    original = explorer_store.get_experiment(manifest['experiment_id'])
    empty = Experiment(name='Delete empty study', scenario='toy_transfer')
    keep = Experiment(name='Keep this study', scenario='toy_transfer')
    for experiment in (empty, keep):
        explorer_store.create_experiment(experiment, key=experiment.id)
    page.evaluate('window.quorum.state.context.limits.max_page_size=1')
    page.locator('header').get_by_role('button', name='Experiments', exact=True).click()
    expect(page.locator('#navigation .experiment-card')).to_have_count(1)
    page.get_by_label('Select all loaded experiments', exact=True).check()
    page.get_by_role('button', name='More experiments', exact=True).click()
    expect(page.locator('#navigation .experiment-card')).to_have_count(2)
    assert page.get_by_label('Select all loaded experiments', exact=True).evaluate('e=>e.indeterminate')
    page.get_by_role('button', name='More experiments', exact=True).click()
    expect(page.locator('#navigation .experiment-card')).to_have_count(3)
    page.get_by_label('Select all loaded experiments', exact=True).check()
    page.get_by_role('button', name='Delete selected experiments (3)', exact=True).click()
    dialog = page.locator('#experiment-delete-dialog')
    expect(dialog).to_contain_text('3 experiment(s), 2 run(s)')
    dialog.get_by_role('button', name='Cancel', exact=True).click()
    assert explorer_store.get_experiment(original['id'])
    page.get_by_label('Select experiment Keep this study', exact=True).uncheck()
    page.get_by_role('button', name='Delete selected experiments (2)', exact=True).click()
    expect(dialog).to_contain_text('2 experiment(s), 2 run(s)')
    page.set_viewport_size({'width': 320, 'height': 900})
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    dialog.get_by_role('button', name='Delete experiments permanently', exact=True).click()
    expect(dialog).to_have_count(0)
    expect(page.locator('#navigation .experiment-card')).to_have_count(1)
    expect(page.locator('#navigation')).to_contain_text('Keep this study')
    page.wait_for_function("async () => (await window.quorum.api('/deletions')).data.every(job => job.state === 'succeeded')")
    expect(page.locator('#deletion-progress')).to_have_count(0)
    for id in (original['id'], empty.id):
        with pytest.raises(NotFound):
            explorer_store.get_experiment(id)
    page.reload()
    expect(page.locator('#navigation .experiment-card')).to_have_count(1)
    page.locator('#navigation').get_by_role('button', name='Keep this study', exact=True).click()
    page.get_by_role('button', name='Delete this experiment', exact=True).click()
    expect(dialog).to_contain_text('1 experiment(s), 0 run(s)')
    dialog.get_by_role('button', name='Delete experiments permanently', exact=True).click()
    expect(page.locator('#navigation')).to_contain_text('No recorded experiments.')
    expect(page.locator('#delete-selected-experiments')).to_be_disabled()
    assert errors == []


def test_experiment_delete_blocks_active_run(browser_app, explorer_store):
    page, manifest, errors = browser_app
    login(page)
    parent = explorer_store.get_run(manifest['runs'][0]['run_id'])
    active = Run(experiment_id=parent['experiment_id'], episode_id=parent['episode_id'])
    explorer_store.create_run(active, key=active.id)
    name = explorer_store.get_experiment(parent['experiment_id'])['name']
    page.locator('header').get_by_role('button', name='Experiments', exact=True).click()
    page.get_by_role('button', name='Delete experiment '+name, exact=True).click()
    dialog = page.locator('#experiment-delete-dialog')
    expect(dialog).to_contain_text('Deletion blocked: active:')
    expect(dialog.get_by_role('button', name='Delete experiments permanently', exact=True)).to_be_disabled()
    dialog.get_by_role('button', name='Cancel', exact=True).click()
    assert explorer_store.get_run(active.id)
    assert errors == []
