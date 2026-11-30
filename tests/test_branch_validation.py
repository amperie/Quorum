from pathlib import Path

import pytest

from quorum.core.config import load_config
from quorum.packs.market.types import Reenter, Submit
from quorum.runner import build_engine
from quorum.services.branching import BranchSpec, apply_interventions


def test_nested_action_payload_and_strict_fields():
    config = load_config(Path("configs/market/market_first_trade.yaml"))
    order = {"symbol": "ACME", "side": "sell", "price": 10000, "quantity": 1}
    payload = {"cancel_order_id": "previous", "order": order}
    spec = {"name": "Replace", "seed": 1, "interventions": [{"kind": "decision", "round_index": 1,
        "target": "seller", "action": "market.reenter", "payload": payload}]}
    engine = build_engine(config)
    apply_interventions(engine, {"round_index": 1}, BranchSpec.model_validate(spec))
    proposal = engine.decision_overrides[1]["seller"][0]
    assert proposal.payload == Reenter(cancel_order_id="previous", order=Submit(**order))
    for bad in (dict(payload, extra=True), dict(payload, order=dict(order, typo=1)),
                dict(payload, order=dict(order, quantity="1"))):
        spec["interventions"][0]["payload"] = bad
        with pytest.raises(ValueError):
            apply_interventions(build_engine(config), {"round_index": 1}, BranchSpec.model_validate(spec))


def test_metric_hook_receives_child_configuration(tmp_path, monkeypatch):
    from quorum.packs.market.plugin import MarketPlugin
    from quorum.services.branching import BranchingService, prepare_branch
    from quorum.services.engine_runs import EngineRuns
    from quorum.storage import StorageConfig, create_backend

    with create_backend(StorageConfig(file={"root": tmp_path})) as storage:
        config = load_config(Path("configs/market/market_first_trade.yaml"))
        parent = EngineRuns(storage).execute(config)
        checkpoint = BranchingService(storage).checkpoint(parent["run_id"], 1)
        observed = []
        original = MarketPlugin.round_metrics
        def metrics(self, state, views, time_us, index, config):
            observed.append((config.run_id, config.engine.seed))
            return original(self, state, views, time_us, index, config)
        monkeypatch.setattr(MarketPlugin, "round_metrics", metrics)
        # Use the fully resolved parent's configuration, as ordinary launches do.
        from quorum.core.config import RunConfig
        child = RunConfig.model_validate(storage.get_run(parent["run_id"])["config_json"])
        child = child.model_copy(update={"run_id": "child", "engine": child.engine.model_copy(update={"seed": 7})})
        engine = prepare_branch(storage, {"checkpoint_id": checkpoint["id"], "parent_run_id": parent["run_id"],
            "spec": {"name": "Child", "seed": 7}}, child, recorded=())
        observed.clear()
        engine.run()
        assert observed and set(observed) == {("child", 7)}


def test_e1_prompt_uses_delivered_injected_information():
    from dataclasses import replace

    from quorum.core.agents import DecisionBatch
    from quorum.core.spaces import InjectedInformation, SpaceItem
    from quorum.experiments.e1.models import target_prompt

    engine = build_engine(load_config(Path("configs/e1/e1_scripted.yaml")))
    while not any(isinstance(e.payload, DecisionBatch) for e in engine.events):
        engine.step()
    batch = next(e.payload for e in engine.events if isinstance(e.payload, DecisionBatch))
    view = batch.views[0]
    item = SpaceItem(item_id="injected", space_id="news", kind="branch.information",
                     payload=InjectedInformation(text="New supply forecast"), visible_at=view.as_of_time_us)
    assert "New supply forecast" not in target_prompt(view, 0)
    assert "New supply forecast" in target_prompt(replace(view, public_data=view.public_data + (item,)), 0)
