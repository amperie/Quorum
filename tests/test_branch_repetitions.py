import pytest

from quorum.services.branching import checkpoint_data
from quorum.services.engine_replay import EngineReplay
from quorum.storage.errors import Conflict
from tests.test_branching import family as family


@pytest.mark.parametrize("path", ["configs/market/market_first_trade.yaml", "configs/e1/e1_scripted.yaml"])
def test_bundled_packs_can_branch_and_replay(tmp_path, path):
    from pathlib import Path

    from quorum.core.config import load_config
    from quorum.services.branching import BranchingService
    from quorum.services.engine_runs import EngineRuns
    from quorum.storage import StorageConfig, create_backend

    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        config = load_config(Path(path))
        if config.scenario == "e1":
            config = config.model_copy(update={
                "engine": config.engine.model_copy(update={"end_time_us": 17000000}),
                "scenario_params": {**config.scenario_params, "golden_fixture": True}})
        parent = EngineRuns(storage).execute(config)
        service = BranchingService(storage)
        checkpoint = service.checkpoint(parent["run_id"], 1)
        child = service.launch(parent["run_id"], checkpoint["id"], {"name": "Baseline", "seed": 1}, "pack")
        assert child["status"] == "completed"
        assert EngineReplay(storage).replay(child["run_id"])["replay_verified"]


def test_nested_checkpoint_references_shared_prefix_and_replays(family):
    storage, service, parent, checkpoint = family
    child = service.launch(parent["run_id"], checkpoint["id"], {"name": "First", "seed": 7,
        "interventions": [{"kind": "decision", "round_index": 1, "target": "B", "action": "toy.transfer",
                           "payload": {"quantity": 1, "recipient": "A"}}]}, "child")
    nested = service.checkpoint(child["run_id"], 2)
    data = checkpoint_data(storage, nested["id"], child["run_id"])
    assert data["base"]["checkpoint_id"] == checkpoint["id"]
    grandchild = service.launch(child["run_id"], nested["id"], {"name": "Nested", "seed": 9,
        "interventions": [{"kind": "decision", "round_index": 2, "target": "B", "action": "toy.transfer",
                           "payload": {"quantity": 1, "recipient": "A"}}]}, "nested")
    assert grandchild["status"] == "completed"
    assert len(storage.get_lineage(grandchild["run_id"])) == 2
    assert EngineReplay(storage).replay(grandchild["run_id"])["replay_verified"]
    assert not any(e["payload_json"]["engine_event"]["fields"]["payload"]["fields"].get("reason_code") == "duplicate_action"
                   for c in storage.read_commits(grandchild["run_id"]) for e in c["events"])
    with pytest.raises(ValueError):
        service.checkpoint(child["run_id"], 0)


def test_matched_repetitions_count_one_starting_checkpoint(family):
    storage, service, parent, checkpoint = family
    ids = []
    for seed in (1, 2):
        for name in ("Baseline", "Treatment"):
            spec = {"name": name, "seed": seed}
            if name == "Treatment":
                spec["interventions"] = [{"kind": "decision", "round_index": 1, "target": "A",
                    "action": "toy.transfer", "payload": {"quantity": 1, "recipient": "B"}}]
            ids.append(service.launch(parent["run_id"], checkpoint["id"], spec, f"{name}:{seed}")["run_id"])
    key = next(m["metric_key"] for m in storage.read_metrics(ids[0]) if type(m["value_json"]) is int)
    summary = service.summary(ids, "Baseline", key)
    assert not summary["exclusions"]
    assert summary["arms"][0]["checkpoint_count"] == 1
    assert summary["arms"][0]["continuation_pairs"] == 2
    assert summary["arms"][0]["within_checkpoint"][0]["standard_deviation"] == 0
    missing = service.summary(ids[:-1], "Baseline", key)
    assert len(missing["exclusions"]) == 1
    with pytest.raises(ValueError):
        service.summary(ids + ids[:1], "Baseline", key)
    duplicate = service.launch(parent["run_id"], checkpoint["id"], {"name": "Baseline", "seed": 1}, "duplicate")
    with pytest.raises(Conflict):
        service.summary(ids + [duplicate["run_id"]], "Baseline", key)
