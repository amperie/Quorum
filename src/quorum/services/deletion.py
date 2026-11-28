"""Explicit, revision-bound deletion of selected runs through public storage APIs."""

from typing import Any

from pydantic import Field

from quorum.storage.errors import Conflict, NotFound
from quorum.storage.models import Model

from .explorer import ExplorerService


class RunDeletion(Model):
    run_ids: list[str] = Field(min_length=1, max_length=100)
    fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def delete_runs(service: ExplorerService, request: RunDeletion) -> dict[str, Any]:
    store = service.storage
    ids = sorted(set(request.run_ids))
    key = "ui-delete:" + (request.fingerprint or "")
    if request.fingerprint:
        try:
            receipt = store.get_operation(key)
        except NotFound:
            pass
        else:
            if sorted(receipt.result.get("runs", [])) != ids:
                raise Conflict("Deletion selection changed")
            store.process_pending_operations()
            return {"data": store.get_operation(key).model_dump(), "meta": service.metadata()}
    plan = store.plan_delete(run_ids=ids)
    # A status change also changes the store revision, invalidating this plan.
    rows = [store.get_run(id) for id in ids]
    active = [row["id"] for row in rows if row["status"] in {"queued", "running", "deleting"} or row.get("recording_pending")]
    blockers = plan.blockers + [f"active:{id}" for id in active]
    if not request.fingerprint:
        return {"data": {"run_ids": ids, "artifact_count": len(plan.artifacts),
                         "blockers": blockers, "fingerprint": plan.fingerprint}, "meta": service.metadata()}
    if blockers or plan.fingerprint != request.fingerprint:
        raise Conflict("Deletion blocked or preview expired")
    store.delete(plan, key=key)
    store.process_pending_operations()
    return {"data": store.get_operation(key).model_dump(), "meta": service.metadata()}
