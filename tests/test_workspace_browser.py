from pathlib import Path

from playwright.sync_api import expect

from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store


def connect(page):
    page.get_by_label('Explorer access token').fill(TOKEN)
    page.get_by_role('button', name='Connect to workspace').click()
    expect(page.locator('#workspace')).to_be_visible()


def test_workspace_hierarchy_has_one_active_surface(browser_app):
    page, manifest, errors = browser_app
    connect(page)
    expect(page.locator('#workspace-title')).to_have_text('Experiments')
    expect(page.locator('#run-browser')).to_have_count(0)
    page.locator('.experiment-card h2 button').first.click()
    expect(page.locator('#story')).to_be_visible()
    expect(page.get_by_label('Experiment metric', exact=True)).to_be_enabled()
    expect(page.locator('.experiment-chart')).to_have_count(1)
    # Incompatible run definitions legitimately produce separate plots.
    expect(page.locator('svg[aria-label^="Experiment "]').first).to_be_visible()
    expect(page.locator('#workspace-title')).not_to_have_text('Experiment workspace')
    Path('data/ui-evidence').mkdir(parents=True, exist_ok=True)
    page.screenshot(path='data/ui-evidence/react-experiment.png', full_page=True)
    expect(page.locator('#run-browser')).to_have_count(0)
    page.get_by_role('button', name='Runs', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(2)
    expect(page.locator('#story')).to_have_count(0)
    page.get_by_role('button', name='Conditions', exact=True).click()
    expect(page.locator('.hierarchy-matrix')).to_be_visible()
    expect(page.locator('#run-browser')).to_have_count(0)
    page.get_by_role('button', name='Runs', exact=True).click()
    page.locator('#runs button[data-run-name]').first.click()
    expect(page.locator('#detail')).to_be_visible()
    expect(page.locator('#run-browser')).to_have_count(0)
    expect(page.locator('#story')).to_have_count(0)
    expect(page.locator('#breadcrumbs')).to_contain_text('seed')
    expect(page.locator('.scale-overview table')).to_be_visible()
    page.screenshot(path='data/ui-evidence/react-run.png', full_page=True)
    page.get_by_role('button', name='Back to runs', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(2)
    page.go_back()
    expect(page.locator('#detail')).to_be_visible()
    page.reload()
    expect(page.locator('#detail')).to_be_visible()
    assert errors == []


def test_run_tabs_preserve_scope_and_fit_mobile(browser_app):
    page, manifest, errors = browser_app
    connect(page)
    page.evaluate('id=>window.quorum.openRun(id)', manifest['runs'][0]['run_id'])
    expect(page.locator('.range-scope')).to_contain_text('Full run')
    expect(page.get_by_label('Timeline axis')).to_have_value('steps')
    expect(page.get_by_label('Overview from · decision step')).to_be_visible()
    page.get_by_role('button', name='Agents & spaces', exact=True).click()
    expect(page.locator('.agents-spaces')).to_contain_text('No named information spaces were recorded')
    expect(page.locator('.shared-filters')).to_be_hidden()
    page.get_by_role('button', name='Overview', exact=True).click()
    expect(page.locator('.task-round-groups button')).to_have_count(0)
    page.get_by_label('Timeline axis').select_option('time')
    expect(page.get_by_label('Overview from · seconds')).to_be_visible()
    page.get_by_label('Timeline axis').select_option('steps')
    expect(page.get_by_label('Overview from · decision step')).to_be_visible()
    page.locator('.skip-link').focus()
    page.keyboard.press('Enter')
    expect(page.locator('#workspace-main')).to_be_focused()
    expect(page.locator('#detail')).to_be_visible()
    page.locator('.overview-bins button').first.click()
    expect(page.locator('.range-scope')).to_contain_text('Selected window')
    page.get_by_role('button', name='Charts', exact=True).click()
    expect(page.locator('.range-scope')).to_contain_text('Selected window')
    page.get_by_role('button', name='Technical evidence', exact=True).click()
    expect(page.locator('#run-technical')).to_be_visible()
    expect(page.locator('#run-provenance')).to_contain_text('Run ID, configuration and provenance')
    for selector in ('#metrics', '#artifacts'):
        assert page.locator(selector).evaluate('el => getComputedStyle(el).maxHeight') == 'none'
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    Path('data/ui-evidence').mkdir(parents=True, exist_ok=True)
    page.screenshot(path='data/ui-evidence/react-mobile.png', full_page=True)
    page.reload()
    expect(page.locator('#run-technical')).to_be_visible()
    assert errors == []


def test_comparison_is_a_dedicated_workspace(browser_app):
    page, manifest, errors = browser_app
    connect(page)
    page.locator('#all-runs').click()
    expect(page.locator('#runs tr')).to_have_count(2)
    page.get_by_label('Select all loaded runs').check()
    page.locator('#compare').click()
    expect(page.locator('#comparison')).to_contain_text('Compare recorded runs')
    expect(page.locator('#run-browser')).to_have_count(0)
    page.get_by_role('button', name='Swap baseline', exact=True).click()
    expect(page.locator('#comparison')).to_contain_text('Compare recorded runs')
    page.get_by_role('button', name='Close comparison', exact=True).click()
    expect(page.locator('#runs tr')).to_have_count(2)
    assert errors == []


def test_startup_error_recovers_and_list_grouping_survives_return(browser_app):
    page, manifest, errors = browser_app
    connect(page)
    page.route('**/context', lambda route: route.fulfill(status=503,
        content_type='application/json', body='{"error":{"message":"Store unavailable"}}'))
    page.reload()
    expect(page.locator('#login-error')).to_contain_text('Store unavailable')
    page.unroute('**/context')
    page.reload()
    expect(page.locator('#workspace')).to_be_visible()
    page.locator('#all-runs').click()
    page.get_by_label('Run name', exact=True).fill('control')
    page.get_by_role('button', name='Apply filters', exact=True).click()
    expect(page.locator('#runs button[data-run-name]')).to_have_count(1)
    page.get_by_label('Group runs').select_option('arm')
    page.locator('#runs button[data-run-name]').click()
    expect(page.locator('#detail')).to_be_visible()
    page.get_by_role('button', name='Back to runs', exact=True).click()
    expect(page.get_by_label('Run name', exact=True)).to_have_value('control')
    expect(page.get_by_label('Group runs')).to_have_value('arm')
    expect(page.locator('#runs button[data-run-name]')).to_have_count(1)
    page.get_by_label('Run name', exact=True).fill('held')
    page.get_by_role('button', name='Apply filters', exact=True).click()
    expect(page.locator('#runs button[data-run-name]')).to_contain_text('held')
    page.go_back()
    expect(page.get_by_label('Run name', exact=True)).to_have_value('control')
    expect(page.locator('#runs button[data-run-name]')).to_contain_text('control')
    assert errors == []
