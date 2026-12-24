import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from playwright.sync_api import expect

from quorum.services.explorer import ExplorerService
from quorum.storage.models import ArtifactSpec, Owner, Run
from quorum.storage.queries import DiscoveryQuery
from quorum.web.app import create_app
from tests.storage_contract import artifact, commit, seed
from tests.test_explorer_browser import browser_app as browser_app
from tests.test_explorer_browser import login
from tests.test_explorer_http import TOKEN
from tests.test_explorer_storage import explorer_store as explorer_store
from tests.test_run_deletion import deletion_api as deletion_api
from tests.test_run_deletion import preview, wait_cleanup


def test_confirmation_returns_while_object_cleanup_is_blocked(deletion_api, monkeypatch):
    client, store, runs = deletion_api
    body, _ = preview(client, runs)
    entered, release = Event(), Event()
    original = store._delete_blob

    def blocked(blob):
        entered.set()
        assert release.wait(15)
        original(blob)

    monkeypatch.setattr(store, "_delete_blob", blocked)
    try:
        with ThreadPoolExecutor() as pool:
            response = pool.submit(client.post, "/api/v1/runs/delete", json=body).result(timeout=3)
        assert response.status_code == 200
        identity = response.json()["data"]["operation_id"]
        assert entered.wait(5)
        progress = client.get("/api/v1/deletions/" + identity).json()["data"][0]
        assert progress["state"] == "pending" and progress["completed_objects"] == 0
        assert progress["total_objects"] == 2  # Each run owns its physical bytes.
        assert client.get("/api/v1/context").status_code == 200
        assert not store.discover(DiscoveryQuery()).items
        assert client.get("/api/v1/deletions/" + identity, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/api/v1/deletions/" + str(uuid4())).status_code == 404
    finally:
        release.set()
    done = wait_cleanup(client, identity)
    assert done["completed_objects"] == done["total_objects"] == 2


def test_cleanup_resumes_after_application_restart(explorer_store, monkeypatch):
    store = explorer_store
    _, _, run = seed(store)
    artifact(store, run)
    receipt = store.delete_run(run.id, key="resume-delete")
    original = store._delete_blob
    monkeypatch.setattr(store, "_delete_blob", lambda blob: (_ for _ in ()).throw(OSError("offline")))
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url="http://127.0.0.1") as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        wait_cleanup(client, receipt.operation_id, retrying=True)
    monkeypatch.setattr(store, "_delete_blob", original)
    with TestClient(create_app(ExplorerService(store), TOKEN), base_url="http://127.0.0.1") as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        done = wait_cleanup(client, receipt.operation_id)
        assert done["completed_objects"] == 1 and not done["retrying_objects"]


def test_postgres_delete_never_loads_whole_tables(remote_backend, monkeypatch):
    from quorum.storage.sql_table import SQLTable

    store = remote_backend
    experiment, episode, run = seed(store)
    survivor = Run(experiment_id=experiment.id, episode_id=episode.id)
    store.create_run(survivor, key=survivor.id)
    artifacts = {}
    for current in (run, survivor):
        commit(store, current, key="commit-" + current.id, record_json={"payload": "x" * 100000})
        artifacts[current.id] = artifact(store, current, name=current.id)
    calls = []
    original = SQLTable.select

    def selected(table, criteria, exclude, fields=None):
        calls.append((table.name.as_string(), fields))
        return original(table, criteria, exclude, fields)

    monkeypatch.setattr(SQLTable, "select", selected)
    monkeypatch.setattr(SQLTable, "items", lambda *a: pytest.fail("Deletion loaded an entire SQL table"))
    started = time.monotonic()
    plan = store.plan_delete(run_id=run.id)
    store.delete(plan, key="fast-delete")
    store.process_pending_operations()
    elapsed = time.monotonic() - started
    assert store.get_operation("fast-delete").state == "succeeded"
    assert all(fields == ("id",) for table, fields in calls if table in {'"events"', '"run_commits"'})
    assert store.read_artifact(artifacts[survivor.id].id) == b"hello"
    print(f"Targeted PostgreSQL deletion and cleanup: {elapsed:.3f}s")


def test_browser_cleanup_progress_survives_reload(browser_app, explorer_store, monkeypatch):
    page, manifest, errors = browser_app
    store = explorer_store
    # Add two distinct objects so intermediate progress is visible.
    for index in range(2):
        spec = ArtifactSpec(owner=Owner(kind="experiment", id=manifest["experiment_id"]), logical_name=f"extra-{index}")
        store.put_artifact(spec, str(index).encode(), key=spec.id)
    original = store._delete_blob
    blocked, release = Event(), Event()

    def slow(blob):
        blocked.set()
        assert release.wait(20)
        original(blob)

    monkeypatch.setattr(store, "_delete_blob", slow)
    login(page)
    page.locator("header").get_by_role("button", name="Experiments", exact=True).click()
    page.get_by_role("button", name="Delete experiment " + store.get_experiment(manifest["experiment_id"])["name"], exact=True).click()
    dialog = page.locator("#experiment-delete-dialog")
    try:
        expect(dialog.get_by_role("button", name="Delete experiments permanently", exact=True)).to_be_enabled()
        dialog.get_by_role("button", name="Delete experiments permanently", exact=True).click()
        expect(dialog).to_have_count(0)
        expect(page.locator("#deletion-progress")).to_contain_text("Cleaning stored objects")
        assert blocked.wait(3)
        page.route("**/api/v1/deletions", lambda route: route.fulfill(status=503, body="unavailable"), times=1)
        page.reload()
        expect(page.locator("#deletion-progress")).to_contain_text("Cleanup status unavailable")
        expect(page.locator("#deletion-progress")).to_contain_text("Cleaning stored objects")
        expect(page.locator("#navigation")).to_contain_text("No recorded experiments")
    finally:
        release.set()
    # This banner describes active cleanup only. Confirm the actual durable
    # operation succeeded before accepting the automatically dismissed banner.
    page.wait_for_function("async () => (await window.quorum.api('/deletions')).data.every(job => job.state === 'succeeded')")
    expect(page.locator("#deletion-progress")).to_be_hidden()
    assert errors == []
