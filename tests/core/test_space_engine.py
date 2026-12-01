import pytest
from test_engine import Change, Config, Scenario, State
from test_spaces import Trade

from quorum.bootstrap import core_registry
from quorum.core.agents import ActorBinding
from quorum.core.config import EngineConfig
from quorum.core.contracts import DomainEvent, Phase, Proposal, ScheduledRequest, TransitionResult
from quorum.core.delivery import Deliver, DeliveryEnvelope, DeliveryStore
from quorum.core.engine import Engine, EngineSnapshot, SpaceEngineSnapshot
from quorum.core.observers import HoldRequest, ObserverBinding, ObserverRuntime, Projection
from quorum.core.recording import IntegrityError, RunRecorder
from quorum.core.replay import replay_run
from quorum.core.space_config import InformationSpaceConfig
from quorum.core.spaces import RedactedPayload, SpaceItem, SpaceWrite


def configuration():
    return {"spaces": [
        {"space_id": "world", "kind": "world", "system_write": True},
        {"space_id": "fast", "kind": "private", "readers": ["A"]},
        {"space_id": "tape", "readers": ["B", "monitor"]},
        {"space_id": "digest", "readers": ["B"]},
        {"space_id": "forum", "readers": ["A", "B"], "writers": ["B"]},
    ], "routes": [
        {"route_id": "fast", "source": "world", "destination": "fast"},
        {"route_id": "tape", "source": "world", "destination": "tape", "version": 2,
         "kinds": ["trade"], "transforms": [{"kind": "redact", "fields": ["owner"]},
                                             {"kind": "delay", "delay_us": 5}]},
        {"route_id": "digest", "source": "tape", "destination": "digest",
         "transforms": [{"kind": "delay", "delay_us": 2}]},
    ]}


class Idle:
    def decide(self, view, context):
        return []


class Monitor:
    def observe(self, observation):
        return ()


class SpaceScenario(Scenario):
    def initial_schedule(self, state):
        return (ScheduledRequest(due_time_us=0, phase=Phase.CONTROL, kind="space.write",
            payload=SpaceWrite(space_id="world", kind="trade", payload=Trade())),)


def make_engine(data=None, scenario=SpaceScenario, sink=None, actors=None, projections=()):
    registry = core_registry()
    for cls in (Config, State, Change, Trade):
        registry.codec.register(cls)
    registry.action("change", Change)
    registry.event("changed", Change)
    registry.scenario("test", Config, scenario)
    observers = ObserverRuntime((ObserverBinding(observer_id="monitor", policy=Monitor(), inputs=frozenset()),), projections)
    return Engine(EngineConfig(end_time_us=10, decision_interval_us=1,
        information_spaces=InformationSpaceConfig.model_validate(data or configuration())),
        registry, "test", Config(), sink=sink, observers=observers,
        actors=actors or (ActorBinding("A", Idle()), ActorBinding("B", Idle())))


def visible(engine, actor, time):
    view = DeliveryStore.view(engine.delivery, actor, time)
    return view.public_data + view.private_data


def test_routing_membership_timing_and_safe_views():
    engine = make_engine()
    assert engine.run().status == "completed"
    assert isinstance(engine.snapshot(), SpaceEngineSnapshot)
    assert len(engine.spaces.sources) == 1
    assert engine.spaces.sources[0].payload == Trade()
    assert [item.space_id for item in visible(engine, "A", 0)] == ["fast"]
    assert visible(engine, "A", 0)[0].payload == Trade()
    assert not visible(engine, "B", 4)
    assert [item.space_id for item in visible(engine, "B", 5)] == ["tape"]
    assert [item.space_id for item in visible(engine, "B", 7)] == ["tape", "digest"]
    assert "secret-owner" not in repr(visible(engine, "B", 9))
    assert not visible(engine, "outsider", 9)
    assert len(visible(engine, "monitor", 9)) == 1
    assert len(engine.spaces.projections) == 4
    observations = [c.command.payload.observation for c in engine.commits if c.command.kind == "core.observe"]
    assert len(observations) == 1
    assert observations[0].time_us == 5
    assert isinstance(observations[0].items[0], SpaceItem)
    assert "secret-owner" not in repr(observations)
    for event in engine.events:
        if event.kind == "core.decided":
            b_view = next(v for v in event.payload.views if v.actor_id == "B")
            assert "secret-owner" not in repr(b_view)
    assert all(isinstance(i.payload, RedactedPayload) for i in visible(engine, "B", 9))


def test_hold_prevents_delivery_observation_and_downstream_propagation():
    engine = make_engine()
    while not any(p.item.space_id == "tape" for p in engine.spaces.projections):
        engine.step()
    tape = next(p for p in engine.spaces.projections if p.item.space_id == "tape")
    engine.scheduler.schedule(ScheduledRequest(due_time_us=1, phase=Phase.MODERATION,
        kind="core.hold", payload=HoldRequest(message_id=tape.item.item_id)))
    assert engine.run().status == "completed"
    assert not visible(engine, "B", 9)
    assert not visible(engine, "monitor", 9)
    assert not any(p.item.space_id == "digest" for p in engine.spaces.projections)
    assert any(e.kind == "core.delivery_skipped" for e in engine.events)
    assert not any(c.command.kind == "core.observe" for c in engine.commits)


@pytest.mark.parametrize("failure", ["sink", "redaction"])
def test_route_failure_is_atomic(failure):
    data = configuration()
    if failure == "redaction":
        data["routes"][1]["transforms"][0]["fields"] = ["typo"]
    engine = make_engine(data)
    engine.step()  # Source commit precedes root delivery and its fan-out.
    before = engine.snapshot()
    commits, events = list(engine.commits), engine.events
    if failure == "sink":
        class BrokenSink:
            def append(self, commit):
                raise OSError("disk full")
        engine.sink = BrokenSink()
    assert engine.run().status == "failed"
    assert engine.snapshot() == before
    assert engine.commits == commits and engine.events == events
    assert len(engine.spaces.projections) == 1


def test_authenticated_agent_write_and_denied_world_write():
    class Writer:
        def decide(self, view, context):
            if context.decision_index:
                return []
            return [Proposal(kind="space.write", client_action_id="forum",
                payload=SpaceWrite(space_id="forum", kind="message", payload=Trade())),
                Proposal(kind="space.write", client_action_id="world",
                payload=SpaceWrite(space_id="world", kind="trade", payload=Trade()))]
    engine = make_engine(actors=(ActorBinding("A", Idle()), ActorBinding("B", Writer())))
    assert engine.run().status == "completed"
    assert len(engine.spaces.sources) == 2
    authored = engine.spaces.sources[1]
    assert authored.origin == "B" and authored.created_at == 1
    assert not any(i.space_id == "forum" for i in visible(engine, "A", 1))
    assert any(i.space_id == "forum" for i in visible(engine, "A", 2))
    denied = [c for c in engine.commits if c.outcome.reason_code == "space_write_forbidden"]
    assert len(denied) == 1 and denied[0].command.actor_id == "B"


def test_privileged_audit_access_required():
    for kind in ("core.space_write", "core.space_source", "core.space_projected",
                 "core.decided", "core.decision_override", "core.round_metrics"):
        with pytest.raises(ValueError, match="privileged"):
            make_engine(projections=(Projection(kind=kind, project=lambda e: e.payload),))


def test_duplicate_delivery_does_not_duplicate_descendants_or_observations():
    engine = make_engine()
    while not any(p.item.space_id == "tape" for p in engine.spaces.projections):
        engine.step()
    tape = next(p for p in engine.spaces.projections if p.item.space_id == "tape")
    engine.scheduler.schedule(ScheduledRequest(due_time_us=6, phase=Phase.DELIVERY,
        kind="core.deliver", payload=Deliver(message_id=tape.item.item_id)))
    assert engine.run().status == "completed"
    assert len(engine.spaces.projections) == 4
    assert sum(c.command.kind == "core.observe" for c in engine.commits) == 1


def test_record_replay_and_topology_mismatch_fail_closed(tmp_path):
    engine = make_engine()
    path = tmp_path / "run"
    RunRecorder(path, engine, {"spaces": configuration()}).finish()
    replay = replay_run(path, engine.registry.codec, lambda inputs, models: make_engine(inputs["spaces"]))
    assert replay.run() == engine.run()
    assert replay.commits == engine.commits
    assert replay.spaces == engine.spaces
    changed = configuration()
    changed["routes"][1]["version"] = 3
    with pytest.raises(IntegrityError):
        replay_run(path, engine.registry.codec, lambda inputs, models: make_engine(changed))


def test_legacy_publications_work_with_spaces():
    class Legacy(SpaceScenario):
        def initial_schedule(self, state):
            return super().initial_schedule(state) + (ScheduledRequest(
                due_time_us=1, phase=Phase.ACTION, kind="change", payload=Change(amount=1)),)

        def transition(self, state, command):
            return TransitionResult(next_state=state, events=(DomainEvent(kind="core.publish",
                payload=DeliveryEnvelope(message_id="legacy", sender_id="system", recipient_ids=("B",),
                    channel="private", available_at=2, payload=Trade(price=200, owner="legacy"))),))
    engine = make_engine(scenario=Legacy)
    assert engine.run().status == "completed"
    assert Trade(price=200, owner="legacy") in visible(engine, "B", 2)


def test_spaces_disabled_preserves_snapshot_shape_and_rejects_writes():
    from test_engine import setup_engine
    engine = setup_engine()
    assert type(engine.snapshot()) is EngineSnapshot
    engine.scheduler.schedule(ScheduledRequest(due_time_us=0, phase=Phase.CONTROL, kind="space.write",
        payload=SpaceWrite(space_id="world", kind="trade", payload=Trade())))
    engine.registry.codec.register(Trade)
    assert engine.run().status == "completed"
    assert engine.commits[0].outcome.reason_code == "spaces_disabled"


@pytest.mark.parametrize("mutate", [
    lambda d: d["spaces"][1].update(readers=["missing"]),
    lambda d: d["spaces"][1].update(writers=["monitor"]),
])
def test_unknown_readers_and_non_actor_writers_rejected(mutate):
    data = configuration()
    mutate(data)
    with pytest.raises(ValueError, match="unknown"):
        make_engine(data)


def test_configuration_rejects_coercion_extra_fields_and_duplicate_members():
    for patch in [{"version": True}, {"extra": 1}, {"version": "2"}]:
        data = configuration()
        data["routes"][0].update(patch)
        with pytest.raises(ValueError):
            InformationSpaceConfig.model_validate(data)
    data = configuration()
    data["spaces"][1]["readers"] = ["A", "A"]
    with pytest.raises(ValueError, match="duplicate"):
        InformationSpaceConfig.model_validate(data)


def test_route_declaration_order_does_not_change_commits():
    first, second = configuration(), configuration()
    second["spaces"].reverse()
    second["routes"].reverse()
    a, b = make_engine(first), make_engine(second)
    assert a.run() == b.run()
    assert a.commits == b.commits


def test_late_hold_preserves_delivered_item_and_existing_descendants():
    engine = make_engine()
    while not any(p.item.space_id == "digest" for p in engine.spaces.projections):
        engine.step()
    tape = next(p for p in engine.spaces.projections if p.item.space_id == "tape")
    engine.scheduler.schedule(ScheduledRequest(due_time_us=6, phase=Phase.MODERATION,
        kind="core.hold", payload=HoldRequest(message_id=tape.item.item_id)))
    assert engine.run().status == "completed"
    assert len(visible(engine, "B", 9)) == 2
    assert next(e.payload for e in engine.events if e.kind == "core.held").reason_code == "too_late"


def test_half_open_horizon_leaves_delayed_projection_pending():
    data = configuration()
    data["routes"][1]["transforms"][1]["delay_us"] = 10
    engine = make_engine(data)
    assert engine.run().status == "completed"
    assert not visible(engine, "B", 10)
    assert any(e.status == "pending" and e.message.available_at == 10 for e in engine.delivery.entries)
    assert not any(p.item.space_id == "digest" for p in engine.spaces.projections)


def test_world_only_routes_work_without_any_actors_or_observers():
    template = make_engine()
    config = EngineConfig(information_spaces=InformationSpaceConfig.model_validate({"spaces": [
        {"space_id": "world", "kind": "world", "system_write": True},
        {"space_id": "archive", "kind": "world"}], "routes": [
        {"route_id": "archive", "source": "world", "destination": "archive"}]}))
    engine = Engine(config, template.registry, "test", Config())
    assert engine.run().status == "completed"
    assert len(engine.spaces.projections) == 2
    assert not visible(engine, "A", 30)


def test_domain_publication_is_system_authored_even_when_actor_triggers_transition():
    class Domain(SpaceScenario):
        def initial_schedule(self, state):
            return (ScheduledRequest(due_time_us=0, phase=Phase.ACTION, kind="change",
                                     actor_id="A", payload=Change(amount=1)),)

        def transition(self, state, command):
            return TransitionResult(next_state=state, events=(DomainEvent(kind="core.space_write",
                payload=SpaceWrite(space_id="world", kind="trade", payload=Trade())),))
    engine = make_engine(scenario=Domain)
    assert engine.run().status == "completed"
    assert engine.spaces.sources[0].origin is None
    assert not visible(engine, "A", 0)
    assert visible(engine, "A", 1)[0].payload == Trade()


def test_space_delivery_namespace_cannot_be_spoofed_by_legacy_publication():
    class Spoof(SpaceScenario):
        def initial_schedule(self, state):
            return (ScheduledRequest(due_time_us=0, phase=Phase.ACTION, kind="change", payload=Change(amount=1)),)

        def transition(self, state, command):
            return TransitionResult(next_state=state, events=(DomainEvent(kind="core.publish",
                payload=DeliveryEnvelope(message_id="space:forged", sender_id="system", recipient_ids=("B",),
                    channel="public", available_at=1, payload=Trade())),))
    engine = make_engine(scenario=Spoof)
    engine.step()  # First agent decision is earlier than ACTION.
    before = engine.snapshot()
    assert engine.run().status == "failed"
    assert engine.snapshot() == before


def test_source_write_sink_failure_leaves_no_source_projection_or_delivery():
    class BrokenSink:
        def append(self, commit):
            raise OSError("full")
    engine = make_engine(sink=BrokenSink())
    before = engine.snapshot()
    assert engine.run().status == "failed"
    assert engine.snapshot() == before
    assert not engine.spaces.sources and not engine.delivery.entries


def test_existing_scenario_view_remains_explicitly_available():
    from quorum.core.contracts import AgentView
    class LegacyView(SpaceScenario):
        def view_for(self, state, actor_id, as_of):
            return AgentView(actor_id=actor_id, as_of_time_us=as_of, private_data=(state,))
    engine = make_engine(scenario=LegacyView)
    assert engine.run().status == "completed"
    assert all(State() in view.private_data for event in engine.events if event.kind == "core.decided"
               for view in event.payload.views)


@pytest.mark.parametrize("target,reason", [("missing", "unknown_space"), ("forum", "space_write_forbidden")])
def test_system_writes_need_explicit_permission(target, reason):
    class Denied(SpaceScenario):
        def initial_schedule(self, state):
            return (ScheduledRequest(due_time_us=0, phase=Phase.CONTROL, kind="space.write",
                payload=SpaceWrite(space_id=target, kind="trade", payload=Trade())),)
    engine = make_engine(scenario=Denied)
    assert engine.run().status == "completed"
    assert engine.commits[0].outcome.reason_code == reason
    assert not engine.spaces.sources and not engine.spaces.projections


def test_route_kind_filter_does_not_create_unmatched_items():
    data = configuration()
    data["routes"][1]["kinds"] = ["news"]
    engine = make_engine(data)
    assert engine.run().status == "completed"
    assert {p.item.space_id for p in engine.spaces.projections} == {"world", "fast"}
    assert not visible(engine, "B", 9)


@pytest.mark.parametrize("field", ["sender", "payload", "view"])
def test_space_identity_cannot_bypass_delivery(field):
    from quorum.core.contracts import AgentView

    forged = SpaceItem(item_id="fake", space_id="fast", kind="trade", payload=Trade(), visible_at=0)

    class Spoof(SpaceScenario):
        def initial_schedule(self, state):
            return (ScheduledRequest(due_time_us=0, phase=Phase.CONTROL,
                                     kind="change", payload=Change(amount=1)),)

        def view_for(self, state, actor_id, as_of):
            return AgentView(actor_id=actor_id, as_of_time_us=as_of,
                             public_data=(forged,) if field == "view" else ())

        def transition(self, state, command):
            if field == "view":
                return TransitionResult(next_state=state)
            return TransitionResult(next_state=state, events=(DomainEvent(kind="core.publish",
                payload=DeliveryEnvelope(message_id="fake", sender_id="information_spaces" if field == "sender" else "system",
                    recipient_ids=("B",), channel="public", available_at=1,
                    payload=forged if field == "payload" else Trade())),))

    engine = make_engine(scenario=Spoof)
    if field == "view":
        engine.step()
    before = engine.snapshot()
    assert engine.run().status == "failed"
    assert engine.snapshot() == before
    assert not visible(engine, "B", 9)


@pytest.mark.parametrize("space", ["missing", "fast"])
def test_feedback_requires_system_write_permission(space):
    with pytest.raises(ValueError):
        make_engine(actors=(ActorBinding("A", Idle(), feedback_latency_us=0, feedback_space_id=space),
                            ActorBinding("B", Idle())))
