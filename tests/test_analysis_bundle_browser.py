from threading import Event
from zipfile import ZipFile

from playwright.sync_api import expect

from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_experiment_share_link_download_and_clipboard_fallback(browser_app, monkeypatch, tmp_path):
    from quorum.services.analysis_bundle import AnalysisBundle

    page, manifest, errors = browser_app
    release = Event()
    original = AnalysisBundle.build
    def delayed(self, experiment_id, progress=None):
        progress('Collecting run evidence', 1, 2)
        assert release.wait(30)
        return original(self, experiment_id, progress=progress)
    monkeypatch.setattr(AnalysisBundle, 'build', delayed)
    login(page)
    page.evaluate("id => {location.hash=encodeURIComponent(JSON.stringify({experiment:id,screen:'experiment'}));}", manifest['experiment_id'])
    page.reload()
    page.get_by_role('button', name='Share with an AI', exact=True).click()
    field = page.get_by_label('Agent download URL')
    expect(field).to_have_value(page.url.split('/#')[0] + f"/api/v1/experiments/{manifest['experiment_id']}/analysis-bundle.zip")
    # HTTP LAN origins often lack clipboard access. Manual selection must work.
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {value:undefined, configurable:true})")
    page.get_by_role('button', name='Copy download link').click()
    expect(page.get_by_role('status').filter(has_text='Select and copy')).to_be_visible()
    button = page.get_by_role('button', name='Download bundle', exact=True)
    expect(button).to_be_disabled()
    page.get_by_role('button', name='Build bundle', exact=True).click()
    try:
        expect(page.get_by_text('Collecting run evidence — 1 of 2 runs (50%)')).to_be_visible()
        expect(page.get_by_role('progressbar')).to_have_attribute('value', '50')
        expect(button).to_be_disabled()
        expect(page.get_by_role('button', name='Building bundle…', exact=True)).to_be_disabled()
        page.locator('.analysis-bundle').screenshot(path=str(tmp_path / 'bundle-progress.png'))
    finally:
        release.set()
    expect(button).to_be_enabled(timeout=30000)
    page.reload()
    page.get_by_role('button', name='Share with an AI', exact=True).click()
    expect(button).to_be_enabled(timeout=30000)
    with page.expect_download() as pending:
        button.click()
    download = pending.value
    assert download.failure() is None
    with ZipFile(download.path()) as archive:
        assert 'AI_INSTRUCTIONS.md' in archive.namelist()
        assert 'README.md' in archive.namelist()
    expect(page.get_by_role('status').filter(has_text='Bundle ready')).to_be_visible()
    page.route('**/analysis-bundle.zip?*', lambda route: route.fulfill(status=400,
        content_type='application/json', body='{"error":{"message":"Analysis bundle exceeds configured byte budget"}}'))
    button.click()
    expect(page.get_by_role('status').filter(has_text='exceeds configured byte budget')).to_be_visible()
    expect(button).to_be_enabled()
    page.set_viewport_size({'width': 360, 'height': 900})
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors
