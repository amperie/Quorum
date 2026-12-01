"""Small identity caches for derived indexes of immutable framework records."""
from collections import OrderedDict
from collections.abc import Callable
from threading import RLock
from typing import Generic, TypeVar

T = TypeVar("T")
V = TypeVar("V")


class IdentityCache(Generic[T, V]):
    def __init__(self, build: Callable[[T], V], capacity: int = 4) -> None:
        self.build, self.capacity = build, capacity
        self.entries: OrderedDict[int, tuple[T, V]] = OrderedDict()
        self.lock = RLock()

    def get(self, value: T) -> V:
        with self.lock:
            key = id(value)
            found = self.entries.get(key)
            if found is not None and found[0] is value:
                self.entries.move_to_end(key)
                return found[1]
            result = self.build(value)
            self.entries[key] = (value, result)
            while len(self.entries) > self.capacity:
                self.entries.popitem(last=False)
            return result
