from quorum.services.explorer import ExplorerService
from quorum.services.inspection import DiffRequest, InspectionService, semantic
from quorum.storage.queries import ViewRequest
from tests.test_branching import family as family


def compare(storage, a, b):
    view = storage.capture_read_view(ViewRequest(run_ids=[a, b]))
    return InspectionService(ExplorerService(storage)).diff(DiffRequest(baseline_id=a, treatment_id=b, view=view))["data"]


def test_unchanged_siblings_have_no_behavior_difference(family):
    storage, service, parent, checkpoint = family
    a = service.launch(parent["run_id"], checkpoint["id"], {"name": "A", "seed": 1}, "a")
    b = service.launch(parent["run_id"], checkpoint["id"], {"name": "B", "seed": 1}, "b")
    data = compare(storage, a["run_id"], b["run_id"])
    assert data["shared_checkpoint"] == checkpoint["id"]
    assert data["first_observation_difference"] is None
    assert data["first_action_difference"] is None
    assert data["first_state_difference"] is None


def test_override_difference_survives_missing_model_coverage(family):
    storage, service, parent, checkpoint = family
    a = service.launch(parent["run_id"], checkpoint["id"], {"name": "Baseline", "seed": 1}, "a")
    b = service.launch(parent["run_id"], checkpoint["id"], {"name": "Treatment", "seed": 1,
        "interventions": [{"kind": "decision", "round_index": 1, "target": "B", "action": "toy.transfer",
                           "payload": {"recipient": "A", "quantity": 1}}]}, "b")
    data = compare(storage, a["run_id"], b["run_id"])
    assert not data["warnings"]
    assert data["first_action_difference"]["sim_time_us"] == 10
    assert data["first_observation_difference"]["sim_time_us"] > 10
    assert data["first_state_difference"]
    assert data["interventions"][1]["spec"]["interventions"][0]["target"] == "B"


def test_space_identity_is_not_information_content():
    left = {"type": "quorum.core.spaces.SpaceItem", "fields": {"item_id": "a", "payload": "same"}}
    right = {"type": "quorum.core.spaces.SpaceItem", "fields": {"item_id": "b", "payload": "same"}}
    assert semantic(left) == semantic(right)


def test_noop_market_children_preserve_logical_ids_and_use_distinct_storage_ids(tmp_path):
    from pathlib import Path

    from quorum.core.config import load_config
    from quorum.services.branching import BranchingService
    from quorum.services.engine_runs import EngineRuns
    from quorum.storage import StorageConfig, create_backend

    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        parent = EngineRuns(storage).execute(load_config(Path("configs/market/market_first_trade.yaml")))
        service = BranchingService(storage)
        checkpoint = service.checkpoint(parent["run_id"], 1)
        a = service.launch(parent["run_id"], checkpoint["id"], {"name": "A", "seed": 1}, "a")
        b = service.launch(parent["run_id"], checkpoint["id"], {"name": "B", "seed": 1}, "b")
        assert a["final_hash"] == b["final_hash"] == parent["final_hash"]
        event_ids = [{e["id"] for c in storage.read_commits(r["run_id"]) for e in c["events"]} for r in (a, b)]
        assert event_ids[0] and event_ids[1] and event_ids[0].isdisjoint(event_ids[1])
        data = compare(storage, a["run_id"], b["run_id"])
        assert data["first_observation_difference"] is None
        assert data["first_action_difference"] is None
        assert data["first_state_difference"] is None
