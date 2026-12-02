"""Explicit, revision-bound deletion of selected runs through public storage APIs."""

from typing import Any

from pydantic import Field

from quorum.storage.errors import Conflict, NotFound
from quorum.storage.models import Model

from .explorer import ExplorerService


class RunDeletion(Model):
    run_ids: list[str] = Field(min_length=1, max_length=100)
    fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class ExperimentDeletion(Model):
    experiment_ids: list[str] = Field(min_length=1, max_length=100)
    fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def delete_experiments(service: ExplorerService, request: ExperimentDeletion) -> dict[str, Any]:
    store = service.storage
    ids = sorted(set(request.experiment_ids))
    key = "ui-delete-experiments:" + (request.fingerprint or "")
    if request.fingerprint:
        try:
            receipt = store.get_operation(key)
        except NotFound:
            pass
        else:
            if sorted(receipt.result.get("experiments", [])) != ids:
                raise Conflict("Deletion selection changed")
            return {"data": store.get_operation(key).model_dump(), "meta": service.metadata()}
    # Include all selected experiments together, but never silently follow children
    # into experiments that the user did not select.
    plan = store.plan_delete(experiment_ids=ids)
    blockers = plan.blockers + store.deletion_blockers(plan.runs)
    if not request.fingerprint:
        return {"data": {"experiment_ids": ids, "run_count": len(plan.runs),
                         "artifact_count": len(plan.artifacts), "blockers": blockers,
                         "fingerprint": plan.fingerprint}, "meta": service.metadata()}
    if blockers:
        raise Conflict("Deletion blocked: " + ", ".join(blockers))
    if plan.fingerprint != request.fingerprint:
        raise Conflict("Deletion preview expired because the store changed; refresh the deletion preview.")
    store.delete(plan, key=key)
    return {"data": store.get_operation(key).model_dump(), "meta": service.metadata()}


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
            return {"data": store.get_operation(key).model_dump(), "meta": service.metadata()}
    plan = store.plan_delete(run_ids=ids)
    # A status change also changes the store revision, invalidating this plan.
    blockers = plan.blockers + store.deletion_blockers(ids)
    if not request.fingerprint:
        return {"data": {"run_ids": ids, "artifact_count": len(plan.artifacts),
                         "blockers": blockers, "fingerprint": plan.fingerprint}, "meta": service.metadata()}
    if blockers:
        raise Conflict("Deletion blocked: " + ", ".join(blockers))
    if plan.fingerprint != request.fingerprint:
        raise Conflict("Deletion preview expired because the store changed; refresh the deletion preview.")
    store.delete(plan, key=key)
    return {"data": store.get_operation(key).model_dump(), "meta": service.metadata()}
