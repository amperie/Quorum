from copy import deepcopy
from enum import IntEnum
import heapq

from .contracts import CommandEnvelope, ScheduledRequest


class Phase(IntEnum):
    DUE = 0
    STATUS = 1
    DELIVERY = 2
    DECISION = 3
    COMMAND = 4
    MODERATION = 5
    METRICS = 6


class Scheduler:
    def __init__(self, snapshot=None):
        snapshot = snapshot or {"next_sequence": 0, "queue": []}
        self.next_sequence = snapshot["next_sequence"]
        if type(self.next_sequence) is not int or self.next_sequence < 0:
            raise ValueError("Invalid scheduler sequence")
        self.queue = []
        seen = set()
        for value in snapshot["queue"]:
            item = CommandEnvelope.model_validate(value)
            if item.sequence >= self.next_sequence or item.sequence in seen or item.command_id != f"command:{item.sequence}":
                raise ValueError("Invalid or duplicate scheduled identity")
            seen.add(item.sequence)
            heapq.heappush(self.queue, (item.due_time_us, item.phase, item.sequence, item))

    def schedule(self, request, *, now=0, phase=0):
        request = ScheduledRequest.model_validate(request)
        if (request.due_time_us, request.phase) < (now, phase):
            raise ValueError("Cannot schedule into the past")
        item = CommandEnvelope(**request.model_dump(), sequence=self.next_sequence,
                               command_id=f"command:{self.next_sequence}")
        self.next_sequence += 1
        heapq.heappush(self.queue, (item.due_time_us, item.phase, item.sequence, item))
        return item

    def peek(self):
        return self.queue[0][3] if self.queue else None

    def pop(self):
        return heapq.heappop(self.queue)[3]

    def snapshot(self):
        return {"next_sequence": self.next_sequence,
                "queue": deepcopy([entry[3].model_dump() for entry in sorted(self.queue)])}
