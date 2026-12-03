"""Versioned structural state identity with weak caches for immutable records.

Canonical JSON remains the recording format. This digest is an explicit alternative
for commit/final state identity; initial-state and artifact checks remain canonical.
"""
from collections import OrderedDict
from enum import IntEnum
from hashlib import sha256
from weakref import ReferenceType, ref

from quorum.core.codec import Codec, canonical_json
from quorum.core.contracts import Record, record_fields


class StateIdentity:
    def __init__(self, codec: Codec, capacity: int | None = None) -> None:
        self.codec, self.capacity = codec, capacity
        self.cache: OrderedDict[int, tuple[ReferenceType[Record], str]] = OrderedDict()
        self.scalars: OrderedDict[tuple[type, object], str] = OrderedDict()

    def digest(self, value: Record) -> str:
        return "merkle-v1:" + self._hash(value)

    def _hash(self, value: object) -> str:
        scalar_key = None
        if isinstance(value, Record):
            name = f"{type(value).__module__}.{type(value).__qualname__}"
            if self.codec.types.get(name) is not type(value):
                raise ValueError(f"unregistered record type: {name}")
            key = id(value)
            saved = self.cache.get(key)
            if saved is not None and saved[0]() is value:
                self.cache.move_to_end(key)
                return saved[1]
            node = ["record", name, value.schema_version,
                    [[field, self._hash(getattr(value, field))] for field in record_fields(type(value))]]
        elif isinstance(value, tuple):
            node = ["tuple", [self._hash(child) for child in value]]
        elif isinstance(value, frozenset):
            node = ["set", sorted(self._hash(child) for child in value)]
        elif value is None or type(value) in (str, bool, int, float) or isinstance(value, IntEnum):
            # Growing command/action sets reuse scalar identities on every commit.
            # Typed keys preserve bool/int/enum identity; hex preserves -0.0.
            scalar_key = (type(value), value.hex() if type(value) is float else value)
            saved_scalar = self.scalars.get(scalar_key)
            if saved_scalar is not None and not isinstance(value, IntEnum):
                self.scalars.move_to_end(scalar_key)
                return saved_scalar
            node = ["scalar", self.codec.encode(value)]
        else:
            raise TypeError("State identity requires immutable values")
        result = sha256(canonical_json(["quorum.state.merkle.v1", node]).encode("utf-8")).hexdigest()
        if scalar_key is not None and not isinstance(value, IntEnum):
            self.scalars[scalar_key] = result
            while len(self.scalars) > 65536:
                self.scalars.popitem(last=False)
        if isinstance(value, Record):
            def discard(reference: ReferenceType[Record]) -> None:
                current = self.cache.get(key)
                if current is not None and current[0] is reference:
                    del self.cache[key]
            self.cache[key] = (ref(value, discard), result)
            # A fixed LRU smaller than the live snapshot thrashes: walking old
            # history evicts the newer nodes before reaching them on every commit.
            # Weak entries follow live records without retaining their payloads.
            while self.capacity is not None and len(self.cache) > self.capacity:
                self.cache.popitem(last=False)
        return result
