import threading
import time

from playwright.sync_api import expect

from tests.storage_contract import seed
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_storage import explorer_store as explorer_store
from tests.test_recording_recovery import crash


def test_recovery_status_refresh_and_experiment_deletion(browser_app, explorer_store, tmp_path, monkeypatch):
    page, _, errors = browser_app
    login(page)
    store = explorer_store
    reconcile = store.recover_recordings
    ready = threading.Event()
    monkeypatch.setattr(store, "recover_recordings", lambda **kwargs: reconcile(**kwargs) if ready.is_set() else [])
    experiment, _, run = seed(store, name="Orphaned recording")
    crash(store, run, tmp_path)
    path = store._raw_path(run.id)
    original = path.read_bytes()
    path.write_bytes(b'{}\n')
    assert reconcile()[0]["status"] == "error"
    page.evaluate("id=>window.quorum.openRun(id)", run.id)
    expect(page.locator(".run-workspace .facts")).to_contain_text("Recovery required")
    expect(page.get_by_role("alert")).to_contain_text("Recording recovery failed")
    expect(page.get_by_text("Evidence has not been published yet.", exact=False)).to_be_visible()
    path.write_bytes(original)
    ready.set()
    deadline = time.monotonic() + 30
    while store.get_run(run.id)["status"] != "incomplete":
        assert time.monotonic() < deadline
        time.sleep(.1)
    page.reload()
    expect(page.locator(".run-workspace .facts")).to_contain_text("incomplete")
    expect(page.get_by_text("Evidence has not been published yet.", exact=False)).to_have_count(0)
    page.locator("header").get_by_role("button", name="Experiments", exact=True).click()
    page.get_by_role("button", name="Delete experiment test", exact=True).click()
    dialog = page.locator("#experiment-delete-dialog")
    confirm = dialog.get_by_role("button", name="Delete experiments permanently", exact=True)
    expect(confirm).to_be_enabled()
    confirm.click()
    expect(dialog).to_have_count(0)
    page.wait_for_function("async () => (await window.quorum.api('/deletions')).data.every(job => job.state === 'succeeded')")
    expect(page.locator("#deletion-progress")).to_have_count(0)
    assert not errors
