"""Generic transactional simulation. Persistence is an injected recording port."""

from copy import deepcopy

from .codec import canonical, digest
from .contracts import EngineConfig, DomainEvent, TransitionResult, ValidationResult
from .scheduler import Scheduler

ENGINE_VERSION = "1"


class EngineFault(Exception):
    """Domain/contract failure; the last committed boundary is unchanged."""


class Engine:
    def __init__(self, config, scenario, recorder, *, policies=None, gateway=None, observers=()):
        self.config = EngineConfig.model_validate(deepcopy(config))
        self.scenario, self.recorder = scenario, recorder
        self.policies, self.gateway, self.observers = policies or {}, gateway, tuple(observers)
        self.snapshot = None
        self.sequence, self.chain_hash, self.pending = 0, None, None

    def initialize(self):
        if self.snapshot is not None or self.pending is not None:
            raise EngineFault("Engine already initialized or awaiting publication")
        try:
            domain = self.scenario.initialize(deepcopy(self.config))
            self.scenario.assert_invariants(deepcopy(domain))
            queue = Scheduler()
            for request in self.scenario.initial_schedule(deepcopy(domain), deepcopy(self.config)):
                queue.schedule(request, now=self.config.start_time_us)
            candidate = {"domain": deepcopy(domain), "scheduler": queue.snapshot(), "processed": 0,
                         "time_us": self.config.start_time_us, "phase": 0, "actions": [],
                         "decision_index": 0, "messages": {}, "events": []}
            canonical(self.scenario.serialize_state(deepcopy(domain)))
        except Exception as exc:
            raise EngineFault("Initialization failed") from exc
        self._publish(candidate, {"kind": "initialize"}, "initialized", [], [], [])

    def _publish(self, candidate, input, outcome, events, scheduled, calls, details=None):
        candidate["events"].extend(deepcopy(events))
        record = {"schema_version": 1, "seq": self.sequence + 1, "previous_hash": self.chain_hash,
                  "input": input, "outcome": outcome, "events": events, "scheduled": scheduled,
                  "details": details or {}, "state_hash": digest(candidate)}
        canonical(record)
        self.pending = (deepcopy(candidate), deepcopy(record), list(calls))
        self.retry_pending()

    def retry_pending(self):
        if self.pending is None:
            raise EngineFault("No prepared transition to retry")
        candidate, record, calls = self.pending
        self.recorder.write(deepcopy(candidate), deepcopy(record), list(calls))
        self.snapshot = candidate
        self.sequence, self.chain_hash = record["seq"], digest(record)
        self.pending = None

    def ready(self):
        if self.snapshot is None:
            return False
        command = Scheduler(self.snapshot["scheduler"]).peek()
        return command is not None and command.due_time_us < self.config.end_time_us

    def step(self):
        if self.pending is not None:
            raise EngineFault("Resolve the pending recording before executing again")
        if not self.ready():
            return False
        if self.snapshot["processed"] >= self.config.max_events:
            raise EngineFault("Maximum event count reached")
        candidate = deepcopy(self.snapshot)
        queue = Scheduler(candidate["scheduler"])
        command = queue.pop()
        candidate.update(time_us=command.due_time_us, phase=command.phase,
                         processed=candidate["processed"] + 1)
        try:
            events, requests, calls, details, outcome = self._dispatch(candidate, command)
            self.scenario.assert_invariants(deepcopy(candidate["domain"]))
            canonical(self.scenario.serialize_state(deepcopy(candidate["domain"])))
            for request in requests:
                queue.schedule(request, now=command.due_time_us, phase=command.phase)
            candidate["scheduler"] = queue.snapshot()
            canonical(candidate)
        except EngineFault:
            raise
        except Exception as exc:
            raise EngineFault("Transition failed; candidate discarded") from exc
        self._publish(candidate, command.model_dump(), outcome, events,
                      [request.model_dump() for request in requests], calls, details)
        return True

    def _dispatch(self, candidate, command):
        schema = self.scenario.actions.get(command.kind)
        if schema is None:
            raise EngineFault("Unregistered action")
        payload = schema.model_validate(command.payload).model_dump()
        if len(canonical(payload)) > self.config.max_payload_bytes:
            raise EngineFault("Action payload exceeds configured limit")
        command = command.model_copy(update={"payload": payload})
        identity = [command.actor_id, command.client_action_id]
        if command.client_action_id and identity in candidate["actions"]:
            result = ValidationResult(accepted=False, reason="duplicate_action")
        else:
            result = ValidationResult.model_validate(self.scenario.validate(deepcopy(candidate["domain"]), deepcopy(command)))
            if command.client_action_id:
                candidate["actions"].append(identity)
        if not result.accepted:
            event = DomainEvent(kind="rejected", payload={"reason": result.reason, "command_id": command.command_id})
            return [event.model_dump()], [], [], {}, result.reason
        transition = TransitionResult.model_validate(self.scenario.transition(deepcopy(candidate["domain"]), deepcopy(command)))
        candidate["domain"] = deepcopy(transition.next_state)
        return [e.model_dump() for e in transition.events], transition.scheduled_requests, [], {}, "accepted"

    def run(self):
        if self.snapshot is None:
            self.initialize()
        while self.step():
            pass
        return deepcopy(self.snapshot)
