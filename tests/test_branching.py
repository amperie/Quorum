from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.services.branching import BranchingService
from quorum.services.engine_replay import EngineReplay
from quorum.services.engine_runs import EngineRuns
from quorum.storage import StorageConfig, create_backend
from quorum.storage.errors import Conflict


@pytest.fixture(params=["file", "postgres_minio"])
def family(request, tmp_path):
    if request.param == "postgres_minio":
        storage = request.getfixturevalue("remote_backend")
        parent = EngineRuns(storage).execute(load_config(Path("configs/toy.yaml")))
        service = BranchingService(storage)
        checkpoint = service.checkpoint(parent["run_id"], 1)
        yield storage, service, parent, checkpoint
        return
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
        parent = EngineRuns(storage).execute(load_config(Path("configs/toy.yaml")))
        service = BranchingService(storage)
        checkpoint = service.checkpoint(parent["run_id"], 1)
        yield storage, service, parent, checkpoint


def test_independent_children_replay_and_idempotency(family):
    storage, service, parent, checkpoint = family
    spec = {"name": "Baseline", "seed": 1}
    a = service.launch(parent["run_id"], checkpoint["id"], spec, "first")
    b = service.launch(parent["run_id"], checkpoint["id"], spec, "second")
    assert a["status"] == b["status"] == "completed"
    for child in (a, b):
        assert EngineReplay(storage).replay(child["run_id"])["replay_verified"]
        assert storage.get_lineage(child["run_id"])[0]["parent_run_id"] == parent["run_id"]
        assert len(storage.read_model_calls(child["run_id"])) == 2
    assert service.launch(parent["run_id"], checkpoint["id"], spec, "first")["reused"]
    with pytest.raises(Conflict):
        service.launch(parent["run_id"], checkpoint["id"], {"name": "Other", "seed": 1}, "first")
    assert service.checkpoint(parent["run_id"], 1)["id"] == checkpoint["id"]


def test_parent_retention_and_bundle_restore(family, tmp_path):
    from quorum.storage.errors import DependencyConflict

    storage, service, parent, checkpoint = family
    child = service.launch(parent["run_id"], checkpoint["id"], {"name": "Child", "seed": 7}, "bundle")
    with pytest.raises(DependencyConflict):
        storage.delete_run(parent["run_id"], key="delete-parent")
    bundle = tmp_path / "family.zip"
    storage.export_bundle(bundle)
    with create_backend(StorageConfig(file={"root": tmp_path / "restored"})) as destination:
        destination.import_bundle(bundle, key="import")
        assert EngineReplay(destination).replay(child["run_id"])["replay_verified"]


def test_inherited_model_budget_is_not_reset(tmp_path):
    config = load_config(Path("configs/toy.yaml")).model_dump()
    config["engine"]["model_budget"]["max_calls"] = 1
    from quorum.core.config import RunConfig
    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        parent = EngineRuns(storage).execute(RunConfig.model_validate(config))
        service = BranchingService(storage)
        checkpoint = service.checkpoint(parent["run_id"], 1)
        child = service.launch(parent["run_id"], checkpoint["id"], {"name": "Limited", "seed": 1}, "limit")
        assert all(c["status"] == "budget_exhausted" for c in storage.read_model_calls(child["run_id"]))
        assert EngineReplay(storage).replay(child["run_id"])["replay_verified"]


def test_decision_override_skips_policy_and_is_recorded(family):
    storage, service, parent, checkpoint = family
    child = service.launch(parent["run_id"], checkpoint["id"], {"name": "Override", "seed": 1,
        "interventions": [{"kind": "decision", "round_index": 1, "target": "B",
                           "action": "toy.transfer", "payload": {"quantity": 1, "recipient": "A"}}]}, "override")
    assert child["status"] == "completed"
    assert len(storage.read_model_calls(child["run_id"])) == 1
    events = [e for c in storage.read_commits(child["run_id"]) for e in c["events"]]
    assert any(e["type"] == "core.decision_override" for e in events)
    assert EngineReplay(storage).replay(child["run_id"])["replay_verified"]


@pytest.mark.parametrize("change", [{"target": "unknown"}, {"round_index": 0},
    {"round_index": 100}, {"action": "core.decide"}, {"payload": {"unexpected": 1}}])
def test_invalid_intervention_does_not_create_child(family, change):
    storage, service, parent, checkpoint = family
    intervention = {"kind": "decision", "round_index": 1, "target": "A",
                    "action": "toy.transfer", "payload": {"quantity": 1, "recipient": "B"}, **change}
    with pytest.raises((ValueError, TypeError)):
        service.launch(parent["run_id"], checkpoint["id"], {"name": "Invalid", "seed": 1,
            "interventions": [intervention]}, "invalid")


def test_information_delivered_before_decision_only_to_target_audience(tmp_path):
    from quorum.core.agents import DecisionBatch
    from quorum.core.config import RunConfig
    from quorum.core.spaces import InjectedInformation, SpaceItem
    from quorum.runner import build_engine

    config = load_config(Path("configs/toy.yaml")).model_dump()
    config["engine"]["information_spaces"] = {"spaces": [
        {"space_id": "private-a", "kind": "private", "readers": ["A"], "system_write": True}]}
    config = RunConfig.model_validate(config)
    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        parent = EngineRuns(storage).execute(config)
        service = BranchingService(storage)
        checkpoint = service.checkpoint(parent["run_id"], 1)
        child = service.launch(parent["run_id"], checkpoint["id"], {"name": "Information", "seed": 1,
            "interventions": [{"kind": "information", "round_index": 1, "target": "private-a",
                               "text": "New evidence"}]}, "info")
        assert child["status"] == "completed"
        codec = build_engine(config).registry.codec
        batches = [codec.decode(c["record_json"]["engine_commit"]) for c in storage.read_commits(child["run_id"])[1:]]
        decision = next(e.payload for c in batches for e in c.events if isinstance(e.payload, DecisionBatch))
        for view in decision.views:
            injected = [i for i in view.private_data if isinstance(i, SpaceItem) and isinstance(i.payload, InjectedInformation)]
            assert bool(injected) == (view.actor_id == "A")
        assert EngineReplay(storage).replay(child["run_id"])["replay_verified"]


@pytest.mark.parametrize("round_index", [0, 1])
def test_incremental_identity_checkpoint_registration_and_child_replay(tmp_path, round_index):
    config = load_config(Path("configs/toy.yaml"))
    config = config.model_copy(update={"engine": config.engine.model_copy(update={"state_identity": "merkle-v1"})})
    with create_backend(StorageConfig(file={"root": tmp_path / "merkle"})) as store:
        parent = EngineRuns(store).execute(config)
        service = BranchingService(store)
        checkpoint = service.checkpoint(parent["run_id"], round_index)
        boundary = store.read_commits(parent["run_id"])[checkpoint["commit_seq"] - 1]
        assert checkpoint["state_hash"] == boundary["state_hash"]
        child = service.launch(parent["run_id"], checkpoint["id"], {"name": "Merkle child", "seed": 1}, "merkle-child")
        assert child["status"] == "completed"
        assert EngineReplay(store).replay(child["run_id"])["replay_verified"]
