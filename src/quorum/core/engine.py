"""Transactional execution independent of any scenario domain."""
from copy import deepcopy
from dataclasses import dataclass, fields, replace
from typing import Any, Callable, Protocol

from quorum.core.agents import ActorBinding, CommandReceipt, DecisionTick, TurnContext, decide_all
from quorum.core.composition import compose
from quorum.core.config import EngineConfig
from quorum.core.contracts import (
    AgentView,
    CommandEnvelope,
    DomainEvent,
    EventEnvelope,
    InitialContext,
    Phase,
    Proposal,
    Record,
    RunResult,
    ScheduledRequest,
    TransitionResult,
    ValidationResult,
)
from quorum.core.delivery import (
    Deliver,
    DeliveryEnvelope,
    DeliveryOutcome,
    DeliveryState,
    DeliveryStore,
    hold,
)
from quorum.core.metrics import RoundMetric, RoundMetrics
from quorum.core.models import ModelCallRecord, ModelGateway
from quorum.core.observers import HoldOutcome, HoldRequest, Observation, Observe, ObserverRuntime
from quorum.core.registry import Registry
from quorum.core.scheduler import Scheduler, SchedulerProtocol, SchedulerSnapshot
from quorum.core.space_runtime import (
    StateVerifier,
    authentic,
    forward,
    projection_by_id,
    provenance,
    publish,
    write_permitted,
)
from quorum.core.spaces import (
    ProjectedItem,
    SpaceDescription,
    SpaceItem,
    SpacePolicyChange,
    SpacePolicyNotice,
    SpaceState,
    SpaceWrite,
    TypedSpace,
    describe_spaces,
)
from quorum.core.state_identity import StateIdentity
from quorum.core.tools import ToolCallRecord


@dataclass(frozen=True, kw_only=True)
class Rejection(Record):
    reason_code: str


@dataclass(frozen=True, kw_only=True)
class EngineSnapshot(Record):
    state: Record
    delivery: DeliveryState
    model_calls: tuple[ModelCallRecord, ...]
    scheduler: SchedulerSnapshot
    next_event_sequence: int
    seen_commands: frozenset[str]
    seen_actions: frozenset[tuple[str, str]]


@dataclass(frozen=True, kw_only=True)
class SpaceEngineSnapshot(EngineSnapshot):
    spaces: SpaceState


@dataclass(frozen=True, kw_only=True)
class Commit(Record):
    sequence: int
    command: CommandEnvelope
    outcome: ValidationResult
    events: tuple[EventEnvelope, ...]
    scheduled: tuple[CommandEnvelope, ...]
    state_hash: str
    failure_reason: str | None = None


class CommitSink(Protocol):
    def append(self, commit: Commit) -> None: ...


class Engine:
    def __init__(self, config: EngineConfig, registry: Registry, scenario_name: str,
                 scenario_config: Record, sink: CommitSink | None = None,
                 namespace: str = "run", actors: tuple[ActorBinding, ...] = (),
                 models: ModelGateway | None = None, episode_id: str = "episode",
                 observers: ObserverRuntime | None = None,
                 scheduler: SchedulerProtocol | None = None, verify_state: StateVerifier | None = None) -> None:
        self.verify_state = verify_state
        registration = registry.scenarios.get(scenario_name)
        self.round_metrics: Callable[[Record, tuple[AgentView, ...], int, int], tuple[RoundMetric, ...]] | None = None
        # Optional pack-owned terminal condition; queued actions/deliveries still drain.
        self.continue_decisions: Callable[[Record], bool] | None = None
        if registration is None or type(scenario_config) is not registration.config_type:
            raise ValueError("unknown scenario or incompatible configuration")
        registry.codec.dumps(scenario_config)
        self.config, self.registry, self.sink = config, registry, sink
        self._identity = StateIdentity(registry.codec)
        self.scenario_name = scenario_name
        self.implementation: dict[str, Any] = {}
        if len({a.actor_id for a in actors}) != len(actors):
            raise ValueError("duplicate actor bindings")
        self.actors = tuple(sorted(actors, key=lambda a: a.actor_id))
        self.models, self.episode_id = models, episode_id
        self.tool_replay: tuple[ToolCallRecord, ...] | None = None
        self.observers = observers or ObserverRuntime()
        self.spaces: SpaceState | None = None
        if config.information_spaces is not None:
            topology = config.information_spaces.topology()
            topology.validate_principals(frozenset(a.actor_id for a in actors), frozenset(self.observers.bindings))
            if any(p.kind in {"core.object_provenance", "core.space_formats_changed", "core.space_source", "core.space_projected", "core.space_write",
                              "core.decided", "core.decision_override", "core.round_metrics"}
                   and p.access != "privileged" for p in self.observers.projections.values()):
                raise ValueError("space audit events require privileged observer access")
            self.spaces = SpaceState(topology=topology)
        for binding in actors:
            if binding.feedback_space_id is not None and (
                self.spaces is None or not self.spaces.topology.can_write(binding.feedback_space_id, None)
            ):
                raise ValueError("feedback space must allow system publication")
        self._model_calls: tuple[ModelCallRecord, ...] = ()
        self.delivery = DeliveryState()
        self.scenario = registration.factory()
        self.scheduler: SchedulerProtocol = scheduler if scheduler is not None else Scheduler(config, namespace)
        expected = Scheduler(config, namespace).snapshot()
        initial_queue = self.scheduler.snapshot()
        if (self.scheduler.config != config or self.scheduler.namespace != namespace
                or any(getattr(initial_queue, f.name) != getattr(expected, f.name)
                       for f in fields(expected))):
            raise ValueError("custom scheduler must be fresh and match engine configuration/namespace")
        self.state = self.scenario.initialize(
            scenario_config, InitialContext(seed=config.seed, start_time_us=config.start_time_us,
                                            end_time_us=config.end_time_us)
        )
        self.scenario.assert_invariants(deepcopy(self.state))
        self.registry.codec.dumps(self.state)
        for request in self.scenario.initial_schedule(deepcopy(self.state)):
            registry.validate_payload(request.kind, request.payload)
            self.scheduler.schedule(request)
        if config.information_spaces:
            for change in config.information_spaces.schedule:
                due = config.start_time_us + change.at_round * config.decision_interval_us
                if due >= config.end_time_us:
                    raise ValueError("scheduled space change outside run")
                self.scheduler.schedule(ScheduledRequest(due_time_us=due, phase=Phase.CONTROL,
                    kind="core.change_space_formats", payload=SpacePolicyChange(
                        space_id=change.space_id, formats=frozenset(change.formats), notify=change.notify)))
        if actors:
            self.scheduler.schedule(ScheduledRequest(
                due_time_us=config.start_time_us, phase=Phase.DECISION,
                kind="core.decide", payload=DecisionTick(decision_index=0),
            ))
        self._events: list[EventEnvelope] = []
        self.commits: list[Commit] = []
        self._seen_commands: frozenset[str] = frozenset()
        self._seen_actions: frozenset[tuple[str, str]] = frozenset()
        self._next_event_sequence = 0
        self._result: RunResult | None = None
        self.metrics_result: Record | None = None
        self.decision_overrides: dict[int, dict[str, tuple[Proposal, ...]]] = {}

    def set_continuation_seed(self, seed: int) -> None:
        if self._result is not None:
            raise ValueError("Cannot reseed a finalized engine")
        self.config = EngineConfig.model_validate({**self.config.model_dump(), "seed": seed})
        self.scheduler.config = self.config

    def state_digest(self, snapshot: EngineSnapshot) -> str:
        if self.config.state_identity == "merkle-v1":
            return self._identity.digest(snapshot)
        return self.registry.codec.digest(snapshot)

    def snapshot(self) -> EngineSnapshot:
        snapshot = (EngineSnapshot if self.spaces is None else SpaceEngineSnapshot)(
            **({"spaces": self.spaces} if self.spaces is not None else {}),
            state=self.state, delivery=self.delivery, model_calls=self._model_calls,
            scheduler=self.scheduler.snapshot(),
            next_event_sequence=self._next_event_sequence,
            seen_commands=self._seen_commands, seen_actions=self._seen_actions,
        )
        return snapshot

    def step(self) -> bool:
        if self._result is not None:
            raise RuntimeError("run is already finalized")
        try:
            return self._step()
        except Exception as exc:
            self._result = RunResult(
                status="failed", final_hash=self.state_digest(self.snapshot()),
                processed_events=self.scheduler.processed_events,
                error=f"{type(exc).__name__}: {exc}",
            )
            raise

    def _step(self) -> bool:
        queue = self.scheduler.fork()
        if queue is self.scheduler:
            raise ValueError("scheduler fork must return an independent queue")
        command = queue.pop()
        if command is None:
            return False
        if command.command_id in self._seen_commands:
            raise ValueError("duplicate command ID")
        self.registry.validate_payload(command.kind, command.payload)
        action_key = (command.actor_id, command.client_action_id)
        duplicate = (command.actor_id is not None and command.client_action_id is not None
                     and action_key in self._seen_actions)
        outcome = (ValidationResult(accepted=False, reason_code="duplicate_action") if duplicate
                   else self._validate(command))
        failure_reason = None
        next_state = self.state
        delivery = self.delivery
        spaces = self.spaces
        projections: tuple[ProjectedItem, ...] = ()
        pending: list[CommandEnvelope] = []
        if outcome.accepted:
            transition = self._transition(command)
            if not isinstance(transition, TransitionResult):
                raise TypeError("scenario must return TransitionResult")
            failure_reason = transition.failure_reason
            next_state = transition.next_state
            if next_state is not self.state:
                self.registry.codec.dumps(next_state)
            self.scenario.assert_invariants(deepcopy(next_state))
            domain_events = transition.events
            for request in transition.scheduled_requests:
                self.registry.validate_payload(request.kind, request.payload)
                pending.append(queue.schedule(request))
            if command.kind == "core.change_space_formats":
                assert spaces is not None and isinstance(command.payload, SpacePolicyChange)
                change = command.payload
                members = tuple(replace(s, formats=change.formats, announced_at=command.due_time_us if change.notify else None)
                    if isinstance(s, TypedSpace) and s.space_id == change.space_id else s
                    for s in spaces.topology.spaces)
                spaces = replace(spaces, topology=replace(spaces.topology, spaces=members))
            if command.kind == "core.hold":
                assert isinstance(command.payload, HoldRequest)
                delivery = hold(delivery, command.payload.message_id).state
            if command.kind == "core.deliver":
                assert isinstance(command.payload, Deliver)
                delivery = DeliveryStore.deliver(delivery, command.payload.message_id,
                                                 command.due_time_us)
                if spaces is not None:
                    parent = projection_by_id(spaces, command.payload.message_id)
                    entry = next(e for e in self.delivery.entries if e.message.message_id == command.payload.message_id)
                    if parent is not None and entry.status == "pending":
                        spaces, projections = forward(spaces, parent, command.due_time_us)
                        readers = spaces.topology.space(parent.item.space_id).readers
                        for observer_id in sorted(readers & self.observers.bindings.keys()):
                            room = spaces.topology.space(parent.item.space_id)
                            if isinstance(room, TypedSpace) and not room.permits(observer_id, parent.item.kind, write=False):
                                continue
                            pending.append(queue.schedule(ScheduledRequest(
                                due_time_us=command.due_time_us, phase=Phase.MODERATION, kind="core.observe",
                                payload=Observe(observer_id=observer_id, observation=Observation(
                                    time_us=command.due_time_us, items=(parent.item,))), causal_id=command.command_id)))
        else:
            domain_events = (DomainEvent(kind="rejected", payload=Rejection(
                reason_code=outcome.reason_code or "rejected"
            )),)
        binding = next((b for b in self.actors if b.actor_id == command.actor_id), None)
        if binding is not None and binding.feedback_latency_us is not None:
            available = max(command.due_time_us + binding.feedback_latency_us,
                            command.due_time_us + (1 if command.phase >= Phase.DELIVERY else 0))
            receipt = CommandReceipt(command_id=command.command_id,
                client_action_id=command.client_action_id, kind=command.kind, accepted=outcome.accepted,
                reason=outcome.reason_code if not outcome.accepted else None, time_us=command.due_time_us)
            if binding.feedback_space_id is not None:
                pending.append(queue.schedule(ScheduledRequest(due_time_us=available, phase=Phase.CONTROL,
                    kind="space.write", payload=SpaceWrite(space_id=binding.feedback_space_id,
                        kind="core.receipt", payload=receipt))))
            else:
                domain_events += (DomainEvent(kind="core.publish", payload=DeliveryEnvelope(
                    message_id=command.command_id + ":receipt", sender_id="framework",
                    recipient_ids=(binding.actor_id,), channel="private", available_at=available,
                    stream_key="receipt:"+command.kind, payload=receipt)),)
        audit_events: tuple[DomainEvent, ...] = ()
        for index, event in enumerate(domain_events):
            if event.kind == "core.space_write":
                if spaces is None or not isinstance(event.payload, SpaceWrite):
                    raise ValueError("space publication requires configured spaces and SpaceWrite")
                available = command.due_time_us + int(command.phase > Phase.DELIVERY)
                origin = command.actor_id if command.kind == "space.write" else None
                spaces, source, root = publish(spaces, event.payload, origin,
                    f"{command.command_id}:space:{index}", command.due_time_us, available, self.verify_state, self._round_start(command.due_time_us))
                descriptor = provenance(source)
                if descriptor is not None:
                    audit_events += (DomainEvent(kind="core.object_provenance", payload=descriptor),)
                projections += (root,)
                audit_events += (DomainEvent(kind="core.space_source", payload=source),)
            if event.kind == "core.publish":
                if not isinstance(event.payload, DeliveryEnvelope):
                    raise TypeError("publish requires DeliveryEnvelope")
                message = event.payload
                if (message.message_id.startswith("space:") or message.sender_id == "information_spaces"
                        or isinstance(message.payload, SpaceItem)):
                    raise ValueError("space delivery IDs, sender and payloads are reserved")
                delivery = DeliveryStore.publish(delivery, message, frozenset(a.actor_id for a in self.actors))
                pending.append(queue.schedule(ScheduledRequest(
                    due_time_us=message.available_at, phase=Phase.DELIVERY,
                    kind="core.deliver", payload=Deliver(message_id=message.message_id), causal_id=command.command_id)))
        for projection in projections:
            assert spaces is not None
            space = spaces.topology.space(projection.item.space_id)
            eligible_readers = frozenset(r for r in space.readers if not isinstance(space, TypedSpace)
                       or space.permits(r, projection.item.kind, write=False))
            message = DeliveryEnvelope(message_id=projection.item.item_id, sender_id="information_spaces",
                recipient_ids=tuple(sorted(eligible_readers)), channel="private" if eligible_readers and space.kind == "private" else "public",
                available_at=projection.item.visible_at, payload=projection.item)
            delivery = DeliveryStore.publish(delivery, message,
                frozenset(a.actor_id for a in self.actors) | self.observers.bindings.keys(), allow_empty=True)
            pending.append(queue.schedule(ScheduledRequest(due_time_us=message.available_at, phase=Phase.DELIVERY,
                kind="core.deliver", payload=Deliver(message_id=message.message_id), causal_id=command.command_id)))
            audit_events += (DomainEvent(kind="core.space_projected", payload=projection),)
        domain_events += audit_events
        next_state, findings = self.observers.audit(next_state, command, domain_events)
        domain_events += findings
        scheduled = tuple(pending)
        events = []
        sequence = self._next_event_sequence
        for event in domain_events:
            self.registry.validate_payload(event.kind, event.payload, event=True)
            events.append(EventEnvelope(
                event_id=f"{self.scheduler.namespace}:e:{sequence}", time_us=command.due_time_us,
                phase=command.phase, sequence=sequence, causal_id=command.command_id,
                actor_id=command.actor_id, kind=event.kind, payload=event.payload,
            ))
            sequence += 1
        notifications = tuple(queue.schedule(r) for r in self.observers.notifications(tuple(events)))
        scheduled += notifications
        seen_commands = self._seen_commands | {command.command_id}
        seen_actions = self._seen_actions
        if command.actor_id is not None and command.client_action_id is not None:
            seen_actions = seen_actions | {(command.actor_id, command.client_action_id)}
        candidate = compose(EngineSnapshot if spaces is None else SpaceEngineSnapshot,
            **({"spaces": spaces} if spaces is not None else {}),
            state=next_state, delivery=delivery,
            model_calls=tuple(self.models.records) if self.models else (),
            scheduler=queue.snapshot(), next_event_sequence=sequence,
            seen_commands=seen_commands, seen_actions=seen_actions,
        )
        commit = Commit(sequence=len(self.commits), command=command, outcome=outcome,
                        events=tuple(events), scheduled=scheduled,
                        state_hash=self.state_digest(candidate), failure_reason=failure_reason)
        # A sink must accept the complete transaction before it becomes visible.
        if self.sink is not None:
            self.sink.append(commit)
        self.state, self.scheduler, self.delivery = next_state, queue, delivery
        self.spaces = spaces
        self._seen_commands, self._seen_actions = seen_commands, seen_actions
        self._next_event_sequence = sequence
        self._model_calls = candidate.model_calls
        self._events.extend(events)
        self.commits.append(commit)
        if failure_reason is not None:
            raise RuntimeError(failure_reason)
        return True

    def _round_start(self, time: int) -> int:
        return time - (time - self.config.start_time_us) % self.config.decision_interval_us

    def _visible_objects(self, items: tuple[Record, ...], actor: str) -> tuple[Record, ...]:
        if self.spaces is None:
            return items
        return tuple(item for item in items if not isinstance(item, SpaceItem)
                     or not isinstance(space := self.spaces.topology.space(item.space_id), TypedSpace)
                     or space.permits(actor, item.kind, write=False))

    def _validate(self, command: CommandEnvelope) -> ValidationResult:
        if command.kind == "space.write":
            if self.spaces is None:
                return ValidationResult(accepted=False, reason_code="spaces_disabled")
            assert isinstance(command.payload, SpaceWrite)
            try:
                allowed = self.spaces.topology.can_write(command.payload.space_id, command.actor_id)
            except ValueError:
                return ValidationResult(accepted=False, reason_code="unknown_space")
            if allowed and not authentic(command.payload, command.actor_id, self.verify_state):
                return ValidationResult(accepted=False, reason_code="untrusted_model_state")
            if allowed and not write_permitted(self.spaces, command.payload, command.actor_id, self._round_start(command.due_time_us)):
                return ValidationResult(accepted=False, reason_code="space_object_forbidden")
            return ValidationResult(accepted=allowed, reason_code=None if allowed else "space_write_forbidden")
        if command.kind.startswith("core."):
            if command.actor_id is not None:
                return ValidationResult(accepted=False, reason_code="reserved_action")
            return ValidationResult(accepted=True)
        return self.scenario.validate(deepcopy(self.state), deepcopy(command))

    def _transition(self, command: CommandEnvelope) -> TransitionResult:
        if command.kind == "core.change_space_formats":
            return self._unchanged(events=(DomainEvent(kind="core.space_formats_changed", payload=command.payload),))
        if command.kind == "space.write":
            return self._unchanged(
                events=(DomainEvent(kind="core.space_write", payload=command.payload),))
        if command.kind == "core.observe":
            if not isinstance(command.payload, Observe):
                raise TypeError("invalid observation command")
            return self.observers.transition(command.payload, self.state, command.due_time_us)
        if command.kind == "core.hold":
            if not isinstance(command.payload, HoldRequest):
                raise TypeError("invalid hold command")
            result = hold(self.delivery, command.payload.message_id)
            return self._unchanged(events=(DomainEvent(
                kind="core.held", payload=HoldOutcome(message_id=command.payload.message_id,
                    applied=result.applied, reason_code=result.reason_code)),))
        if command.kind == "core.deliver":
            if not isinstance(command.payload, Deliver):
                raise TypeError("invalid delivery command")
            target = next(e for e in self.delivery.entries
                          if e.message.message_id == command.payload.message_id)
            actual = target.status == "pending"
            return self._unchanged(events=(DomainEvent(
                kind="core.delivered" if actual else "core.delivery_skipped",
                payload=DeliveryOutcome(message_id=command.payload.message_id, delivered=actual,
                    reason_code="delivered" if actual else target.status)),))
        if command.kind != "core.decide":
            return self.scenario.transition(deepcopy(self.state), deepcopy(command))
        if command.phase != Phase.DECISION or not isinstance(command.payload, DecisionTick):
            raise ValueError("invalid decision event")
        views = []
        for binding in self.actors:
            view = self.scenario.view_for(deepcopy(self.state), binding.actor_id, command.due_time_us)
            if view.actor_id != binding.actor_id or view.as_of_time_us != command.due_time_us:
                raise ValueError("scenario returned mismatched view identity/time")
            if any(isinstance(item, (SpaceItem, SpaceDescription)) for item in view.public_data + view.private_data):
                raise ValueError("space items must arrive through space delivery")
            delivered = DeliveryStore.view(self.delivery, binding.actor_id, command.due_time_us)
            notices = tuple(SpacePolicyNotice(space_id=s.space_id, changed_at=command.due_time_us)
                for s in self.spaces.topology.spaces if isinstance(s, TypedSpace) and s.announced_at == command.due_time_us
                and binding.actor_id in s.readers | s.writers) if self.spaces else ()
            views.append(AgentView(
                actor_id=binding.actor_id, as_of_time_us=command.due_time_us,
                public_data=view.public_data + self._visible_objects(delivered.public_data, binding.actor_id),
                private_data=view.private_data + self._visible_objects(delivered.private_data, binding.actor_id) + (
                    describe_spaces(self.spaces.topology, binding.actor_id) if self.spaces else ()) + notices,
            ))
        batch = decide_all(self.actors, tuple(views), self.config, self.registry, TurnContext(
            time_us=command.due_time_us, decision_index=command.payload.decision_index, tool_replay=self.tool_replay,
        ), models=self.models, episode_id=self.episode_id, run_id=self.scheduler.namespace,
            overrides=self.decision_overrides.get(command.payload.decision_index))
        pending = batch.requests
        next_time = command.due_time_us + self.config.decision_interval_us
        continuing = self.continue_decisions(deepcopy(self.state)) if self.continue_decisions else True
        if type(continuing) is not bool:
            raise TypeError("Decision continuation hook must return bool")
        if next_time < self.config.end_time_us and continuing:
            pending += (ScheduledRequest(
                due_time_us=next_time, phase=Phase.DECISION, kind="core.decide",
                payload=DecisionTick(decision_index=command.payload.decision_index + 1),
                causal_id=command.command_id,
            ),)
        samples = self.round_metrics(deepcopy(self.state), deepcopy(tuple(views)), command.due_time_us,
                                     command.payload.decision_index) if self.round_metrics else ()
        if not isinstance(samples, tuple):
            raise TypeError("Round metric hooks must return an immutable tuple")
        metrics = (DomainEvent(kind="core.round_metrics", payload=RoundMetrics(
            round_index=command.payload.decision_index, samples=samples)),) if samples else ()
        return self._unchanged(scheduled_requests=pending,
            events=(DomainEvent(kind="core.decided", payload=batch),) + batch.events + metrics)

    def _unchanged(self, *, events: tuple[DomainEvent, ...] = (),
                   scheduled_requests: tuple[ScheduledRequest, ...] = ()) -> TransitionResult:
        return compose(TransitionResult, next_state=self.state, events=events,
                       scheduled_requests=scheduled_requests, failure_reason=None)

    @property
    def events(self) -> tuple[EventEnvelope, ...]:
        return tuple(self._events)

    def run(self, should_stop: Callable[[], bool] | None = None) -> RunResult:
        if self._result is not None:
            return self._result
        error = None
        cancelled = False
        try:
            while True:
                if should_stop is not None and should_stop():
                    cancelled = True
                    break
                if not self.step():
                    break
            metrics = self.scenario.metrics(deepcopy(self.state), deepcopy(self.events))
            if not isinstance(metrics, Record):
                raise TypeError("scenario metrics must return a registered Record")
            self.registry.codec.dumps(metrics)
            self.metrics_result = metrics
            if self.models is not None and not cancelled:
                self.models.assert_replay_consumed()
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        self._result = RunResult(
            status="failed" if error else "cancelled" if cancelled else "completed",
            final_hash=self.state_digest(self.snapshot()),
            processed_events=self.scheduler.processed_events, error=error,
        )
        return self._result
