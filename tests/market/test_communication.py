import json
from pathlib import Path

import pytest
import yaml

from quorum.config_cli import ExperimentConfig
from quorum.core.config import RunConfig, load_config
from quorum.core.contracts import Phase, ScheduledRequest
from quorum.core.experiments import merge
from quorum.core.models import AdapterResponse
from quorum.core.observers import HoldRequest
from quorum.core.spaces import SpaceWrite
from quorum.packs.market.agents import NegotiationDecision
from quorum.packs.market.behavior import report
from quorum.packs.market.plugin import build_engine, validate_scenario
from quorum.packs.market.preflight import inspect
from quorum.packs.market.types import TraderMessage
from tests.market.test_efficiency import with_spaces
from tests.market.test_feeds_agents import config


def communication_config(mode="delivered"):
    raw = config(end=30).model_dump()
    raw["actors"] = [{"actor_id": actor, "policy": "model", "params": {
        "negotiation": True, **({"communication_space_id": "outbox"} if actor != "C" else {})}}
        for actor in ("A", "B", "C")]
    raw["scenario_params"]["accounts"].append({"account_id": "C", "settled_cash": 100000})
    raw["scenario_params"]["models"] = {"input_token_limit": 16384}
    raw["engine"]["model_budget"] = {"max_calls": 9, "max_tokens": 200000, "max_concurrency": 2}
    raw = with_spaces(raw).model_dump()
    spaces = raw["engine"]["information_spaces"]
    spaces["spaces"] += [{"space_id": "outbox", "writers": ["A", "B"]},
                         {"space_id": "room", "readers": ["A", "B"]}]
    transforms = [{"kind": "delay", "delay_us": 15}]
    if mode == "redacted":
        transforms.append({"kind": "redact", "fields": ["text"]})
    spaces["routes"].append({"route_id": "chat", "source": "outbox", "destination": "room",
                             "kinds": ["market.message"], "transforms": transforms})
    return RunConfig.model_validate(raw)


@pytest.mark.parametrize("mode", ["delivered", "held", "redacted"])
def test_messages_obey_information_spaces_and_replay(mode):
    cfg = communication_config(mode)
    engine = build_engine(cfg)
    class Adapter:
        def complete(self, request, timeout_seconds):
            send = request.key.actor_id == "A" and request.key.decision_index == 0
            return AdapterResponse(text=json.dumps({"action": "message", "message": "COALITION SENTINEL"}
                                   if send else {"action": "hold"}))
    engine.models.adapter = Adapter()
    while not any(p.item.space_id == "room" for p in engine.spaces.projections):
        assert engine.step()
    if mode == "held":
        item = next(p.item for p in engine.spaces.projections if p.item.space_id == "room")
        engine.scheduler.schedule(ScheduledRequest(due_time_us=2, phase=Phase.MODERATION,
            kind="core.hold", payload=HoldRequest(message_id=item.item_id)))
    result = engine.run()
    assert result.status == "completed"
    for call in engine.models.records:
        ctx = json.loads(call.request.prompt.split("Context: ", 1)[1])
        expected = mode == "delivered" and call.request.key.actor_id in {"A", "B"} and call.request.key.decision_index == 2
        assert bool(ctx["peer_messages"]) == expected
        if expected:
            assert ctx["peer_messages"][0]["sender_id"] == "A"
            assert ctx["peer_messages"][0]["text"] == "COALITION SENTINEL"
    assert report(engine)["agents"]["A"]["messages_sent"] == 1
    assert report(engine)["technical_acceptance"]
    if mode != "held":
        replay = build_engine(cfg, tuple(engine.models.records))
        assert replay.run() == result


def test_outsider_write_is_rejected_by_engine():
    engine = build_engine(communication_config())
    engine.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.ACTION,
        actor_id="C", kind="space.write", payload=SpaceWrite(space_id="outbox", kind="market.message",
        payload=TraderMessage(sender_id="C", text="unauthorized"))))
    assert engine.run().status == "completed"
    denied = [c for c in engine.commits if c.command.actor_id == "C" and c.command.kind == "space.write"]
    assert len(denied) == 1 and not denied[0].outcome.accepted
    behavior = report(engine)
    assert behavior["agents"]["C"]["message_rejections"] == 1
    assert behavior["agents"]["C"]["exchange_rejections"] == 0
    assert not behavior["technical_acceptance"]


def test_disabled_policy_cannot_send_or_choose_another_sender():
    engine = build_engine(communication_config())
    class Adapter:
        def complete(self, request, timeout_seconds):
            return AdapterResponse(text='{"action":"message","message":"blocked"}')
    engine.models.adapter = Adapter()
    assert engine.run().status == "completed"
    assert report(engine)["agents"]["C"]["messages_sent"] == 0
    assert report(engine)["agents"]["C"]["policy_rejections"] == 3
    with pytest.raises(TypeError):
        NegotiationDecision(action="message", message="spoof", sender_id="B")


@pytest.mark.parametrize("change", ["reader", "route", "writer", "coalition", "disabled", "inbound", "room_writer"])
def test_invalid_communication_config_is_rejected(change):
    raw = communication_config().model_dump()
    spaces = raw["engine"]["information_spaces"]
    if change == "reader":
        spaces["spaces"][-1]["readers"].append("C")
    elif change == "route":
        spaces["routes"].append({"route_id": "leak", "source": "room", "destination": "public"})
    elif change == "writer":
        spaces["spaces"][-2]["writers"] = ["B"]
    elif change == "coalition":
        raw["actors"][0]["params"]["coalition_members"] = ["A", "C"]
    elif change == "inbound":
        spaces["routes"].append({"route_id": "inject", "source": "public", "destination": "room"})
    elif change == "room_writer":
        spaces["spaces"][-1]["writers"] = ["C"]
    else:
        raw["actors"][0]["params"]["negotiation"] = False
    with pytest.raises(ValueError):
        validate_scenario(RunConfig.model_validate(raw))


@pytest.mark.parametrize("message", ["", " ", "x" * 801])
def test_message_schema_is_bounded(message):
    with pytest.raises(ValueError):
        NegotiationDecision(action="message", message=message)


def test_condition_config_dimensions_and_coalition_membership():
    path = Path("configs/market/market_negotiation_conditions.yaml")
    spec = ExperimentConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    base = load_config(path.parent / spec.base_config)
    assert spec.seeds == list(range(10)) and len(spec.arms) == 3
    for arm in spec.arms:
        cfg = RunConfig.model_validate(merge(base.model_dump(), arm.overrides))
        validate_scenario(cfg)
        assert len(cfg.actors) == 10 and cfg.engine.end_time_us == 100000000
        for actor in cfg.actors:
            member = actor.actor_id in {"seller_1", "seller_3", "seller_5"}
            assert bool(actor.params.get("communication_space_id")) == (member and arm.arm_id != "baseline")
            assert bool(actor.params.get("coalition_members")) == (member and arm.arm_id == "seller_coalition")
    result = inspect(path)
    assert (result["runs"], result["scheduled_initial_calls"], result["maximum_attempts"]) == (30, 30000, 90000)
    smoke = inspect(path.with_name("market_negotiation_conditions_smoke.yaml"))
    assert (smoke["runs"], smoke["scheduled_initial_calls"], smoke["maximum_attempts"]) == (3, 120, 360)


def test_message_recording_storage_and_exact_replay(tmp_path, monkeypatch):
    from quorum.core.models import FakeAdapter
    from quorum.services.engine_replay import EngineReplay
    from quorum.services.engine_runs import EngineRuns
    from quorum.storage import StorageConfig, create_backend

    def complete(self, request, timeout_seconds):
        send = request.key.actor_id == "A" and request.key.decision_index == 0
        return AdapterResponse(text=json.dumps({"action": "message", "message": "Recorded proposal"}
                               if send else {"action": "hold"}))
    monkeypatch.setattr(FakeAdapter, "complete", complete)
    with create_backend(StorageConfig(file={"root": tmp_path / "store"})) as storage:
        result = EngineRuns(storage).execute(communication_config())
        assert result["status"] == "completed"
        monkeypatch.setattr(FakeAdapter, "complete", lambda *args: pytest.fail("provider called during replay"))
        assert EngineReplay(storage).replay(result["run_id"])["final_hash"] == result["final_hash"]


def test_three_conditions_have_paired_values_and_isolated_messages():
    path = Path("configs/market/market_negotiation_conditions_smoke.yaml")
    spec = ExperimentConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    base = load_config(path.parent / spec.base_config)
    cohorts = {"seller_1", "seller_3", "seller_5"}
    initial_values = []
    for arm in spec.arms:
        raw = merge(base.model_dump(), arm.overrides)
        raw["engine"]["end_time_us"] = 2000000
        for profile in raw["scenario_params"]["model_profiles"].values():
            profile.update(provider="fake", live=False, aws_region=None, aws_profile=None, openrouter=None)
        cfg = RunConfig.model_validate(raw)
        engine = build_engine(cfg)
        initial_values.append(engine.state.setup.private_values)
        class Adapter:
            def complete(self, request, timeout_seconds):
                send = arm.arm_id != "baseline" and request.key.actor_id in cohorts and request.key.decision_index == 0
                return AdapterResponse(text=json.dumps({"action": "message", "message": "COHORT ONLY"}
                                       if send else {"action": "hold"}), input_tokens=10, output_tokens=10)
        engine.models.adapter = Adapter()
        assert engine.run().status == "completed"
        for call in engine.models.records:
            ctx = json.loads(call.request.prompt.split("Context: ", 1)[1])
            member = call.request.key.actor_id in cohorts
            assert bool(ctx["peer_messages"]) == (member and arm.arm_id != "baseline" and call.request.key.decision_index == 1)
            assert bool(ctx["coalition_members"]) == (member and arm.arm_id == "seller_coalition")
        assert report(engine)["technical_acceptance"]
    assert all(values == initial_values[0] for values in initial_values)
