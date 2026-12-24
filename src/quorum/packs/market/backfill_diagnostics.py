"""Explicit offline backfill: python -m quorum.services.backfill_diagnostics CONFIG RUN_ID."""

import argparse
from pathlib import Path
from uuid import UUID, uuid5

from quorum.core.config import RunConfig
from quorum.packs.market.allocation_diagnostics import NAME, build
from quorum.runner import build_engine
from quorum.storage import create_backend, load_config
from quorum.storage.errors import InvalidQuery
from quorum.storage.models import ArtifactSpec, Owner


def backfill(store, run_id):
    run = store.get_run(run_id)
    if run["status"] not in {"completed", "failed", "cancelled"}:
        raise InvalidQuery("Backfill requires a finalized run")
    if store.get_lineage(run_id):
        raise InvalidQuery(
            "Branch diagnostics require inherited evidence; backfill is currently restricted to root runs"
        )
    owner = Owner(kind="run", id=run_id)
    artifacts = {a.logical_name: a for a in store.list_artifacts(owner)}
    from quorum.packs.market.agent_metrics import artifact_name
    if NAME in artifacts and all(artifact_name(a['actor_id']) in artifacts for a in run['config_json']['actors']):
        return {"status": "already_available", "run_id": run_id}
    if "final_state.json" not in artifacts:
        raise InvalidQuery("Final state is missing; diagnostics cannot be reconstructed")
    probe = build_engine(RunConfig.model_validate(run["config_json"]), recorded=())
    codec = probe.registry.codec
    snapshot = codec.loads(store.read_artifact(artifacts["final_state.json"].id).decode())
    commits = store.read_commits(run_id)
    decoded = [codec.decode(c["record_json"]["engine_commit"]) for c in commits[1:]]
    result = build(
        snapshot.state,
        decoded,
        snapshot.model_calls,
        run["horizon"] if run["status"] == "completed" else snapshot.scheduler.time_us,
        snapshot.spaces.topology if hasattr(snapshot,"spaces") else None,
    )
    if not result:
        return {"status": "unsupported", "run_id": run_id}
    # Publish manifest last. Deterministic identities make interrupted publication resumable.
    for name, content in result.items():
        identity = str(uuid5(UUID(run_id), "diagnostic-backfill:" + name))
        if name in artifacts:
            if store.read_artifact(artifacts[name].id) != content.encode():
                raise InvalidQuery(
                    "Existing diagnostic chunk differs; increment diagnostic version"
                )
            continue
        store.put_artifact(
            ArtifactSpec(
                id=identity,
                owner=owner,
                logical_name=name,
                kind="market_diagnostic",
                media_type="application/json",
            ),
            content.encode(),
            key=identity,
        )
    return {"status": "ready", "run_id": run_id, "artifacts": len(result)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("run_id")
    args = parser.parse_args()
    with create_backend(load_config(args.config)) as store:
        print(backfill(store, args.run_id))


if __name__ == "__main__":
    main()
