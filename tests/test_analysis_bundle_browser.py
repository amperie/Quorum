from io import BytesIO
from zipfile import ZipFile

from playwright.sync_api import expect

from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store


def test_experiment_share_link_download_and_clipboard_fallback(browser_app):
    page, manifest, errors = browser_app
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
    response = page.request.get(field.input_value())
    assert response.status == 200
    with ZipFile(BytesIO(response.body())) as archive:
        assert 'AI_INSTRUCTIONS.md' in archive.namelist()
        assert 'README.md' in archive.namelist()
    page.set_viewport_size({'width': 360, 'height': 900})
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors
