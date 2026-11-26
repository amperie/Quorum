"""Single-threaded discrete-event scheduling on integer simulated time."""
import heapq
from dataclasses import dataclass

from quorum.core.config import EngineConfig
from quorum.core.contracts import CommandEnvelope, Phase, Record, ScheduledRequest


@dataclass(frozen=True, kw_only=True)
class SchedulerSnapshot(Record):
    time_us: int
    phase: Phase
    next_sequence: int
    processed_events: int
    pending: tuple[CommandEnvelope, ...]


class Scheduler:
    def __init__(self, config: EngineConfig, namespace: str = "run") -> None:
        self.config = config
        self.namespace = namespace
        self.time_us = config.start_time_us
        self.phase = Phase.CONTROL
        self.next_sequence = 0
        self.processed_events = 0
        self._queue: list[tuple[int, Phase, int, CommandEnvelope]] = []

    def schedule(self, request: ScheduledRequest) -> CommandEnvelope:
        if (request.due_time_us, request.phase) < (self.time_us, self.phase):
            raise ValueError("cannot schedule in the past or an earlier current-time phase")
        sequence = self.next_sequence
        item = CommandEnvelope(
            command_id=f"{self.namespace}:c:{sequence}", actor_id=request.actor_id,
            due_time_us=request.due_time_us, phase=request.phase, sequence=sequence,
            causal_id=request.causal_id, kind=request.kind, payload=request.payload,
            client_action_id=request.client_action_id,
        )
        heapq.heappush(self._queue, (item.due_time_us, item.phase, sequence, item))
        self.next_sequence += 1
        return item

    def peek(self) -> CommandEnvelope | None:
        return self._queue[0][3] if self._queue else None

    def pop(self) -> CommandEnvelope | None:
        next_item = self.peek()
        if next_item is None or next_item.due_time_us >= self.config.end_time_us:
            return None
        if self.processed_events >= self.config.max_events:
            raise RuntimeError(f"max_events exceeded before {next_item.command_id}")
        item = heapq.heappop(self._queue)[3]
        self.time_us, self.phase = item.due_time_us, item.phase
        self.processed_events += 1
        return item

    def snapshot(self) -> SchedulerSnapshot:
        return SchedulerSnapshot(
            time_us=self.time_us, phase=self.phase, next_sequence=self.next_sequence,
            processed_events=self.processed_events,
            pending=tuple(entry[3] for entry in sorted(self._queue)),
        )

    def fork(self) -> "Scheduler":
        """Copy candidate queue state for a transaction, not a persisted run fork."""
        result = Scheduler(self.config, self.namespace)
        result.time_us, result.phase = self.time_us, self.phase
        result.next_sequence = self.next_sequence
        result.processed_events = self.processed_events
        result._queue = self._queue.copy()
        return result
