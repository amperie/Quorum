"""Canonical JSON and explicit record decoding; never imports serialized names."""
import hashlib
import json
import math
from dataclasses import fields
from enum import IntEnum
from typing import Any

from quorum.core.contracts import Record, record_fields


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


class Codec:
    def __init__(self) -> None:
        self.types: dict[str, type[Record] | type[IntEnum]] = {}

    def register(self, cls: type[Record] | type[IntEnum]) -> None:
        name = f"{cls.__module__}.{cls.__qualname__}"
        if name in self.types:
            raise ValueError(f"duplicate record type: {name}")
        if not issubclass(cls, (Record, IntEnum)):
            raise ValueError("only records and enums can be registered")
        if issubclass(cls, Record) and (
            "__dataclass_fields__" not in cls.__dict__
            or not getattr(cls, "__dataclass_params__").frozen
        ):
            raise ValueError("registered records must be frozen")
        self.types[name] = cls

    def encode(self, value: object) -> object:
        return self._encode(value, False)

    def _encode(self, value: object, in_record: bool, memo: dict[int, object] | None = None) -> object:
        if value is None or type(value) in (str, bool, int):
            return value
        if type(value) is float:
            if not math.isfinite(value):
                raise ValueError("nonfinite number")
            return value
        if isinstance(value, (Record, IntEnum)):
            name = f"{type(value).__module__}.{type(value).__qualname__}"
            if self.types.get(name) is not type(value):
                raise ValueError(f"unregistered record type: {name}")
            if isinstance(value, IntEnum):
                return {"type": name, "enum": value.value}
            if memo is not None and id(value) in memo:
                return memo[id(value)]
            encoded = {"type": name, "version": value.schema_version,
                       "fields": {key: self._encode(getattr(value, key), True, memo)
                                  for key in record_fields(type(value))}}
            if memo is not None:
                memo[id(value)] = encoded
            return encoded
        if isinstance(value, tuple):
            return {"tuple": [self._encode(v, in_record, memo) for v in value]}
        if isinstance(value, frozenset):
            return {"set": sorted((self._encode(v, in_record, memo) for v in value), key=canonical_json)}
        if not in_record and isinstance(value, dict) and all(type(k) is str for k in value):
            return {"map": {k: self._encode(v, False, memo) for k, v in value.items()}}
        raise TypeError(f"unsupported serialization type: {type(value).__name__}")

    def decode(self, value: Any) -> object:
        if value is None or type(value) in (str, bool, int):
            return value
        if type(value) is float:
            if not math.isfinite(value):
                raise ValueError("nonfinite number")
            return value
        if type(value) is not dict:
            raise ValueError("invalid encoded value")
        if set(value) == {"tuple"} and type(value["tuple"]) is list:
            return tuple(self.decode(v) for v in value["tuple"])
        if set(value) == {"set"} and type(value["set"]) is list:
            return frozenset(self.decode(v) for v in value["set"])
        if set(value) == {"map"} and type(value["map"]) is dict:
            return {k: self.decode(v) for k, v in value["map"].items()}
        cls = self.types.get(value.get("type", ""))
        if cls is None:
            raise ValueError("unregistered encoded type")
        if issubclass(cls, IntEnum):
            if set(value) != {"type", "enum"} or type(value["enum"]) is not int:
                raise ValueError("invalid encoded enum")
            return cls(value["enum"])
        if set(value) != {"type", "version", "fields"} or type(value["version"]) is not int or value["version"] != cls.schema_version:
            raise ValueError("invalid record schema")
        if type(value["fields"]) is not dict:
            raise ValueError("invalid record fields")
        expected = {f.name for f in fields(cls)}
        if set(value["fields"]) != expected:
            raise ValueError("record fields do not match schema")
        return cls(**{k: self.decode(v) for k, v in value["fields"].items()})

    def dumps(self, value: object) -> str:
        # Call-local sharing avoids repeat traversal without exposing aliased JSON
        # containers from encode(), or hiding mutations between calls.
        return canonical_json(self._encode(value, False, {}))

    def loads(self, text: str) -> object:
        def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, val in pairs:
                if key in result:
                    raise ValueError("duplicate JSON key")
                result[key] = val
            return result
        return self.decode(json.loads(text, object_pairs_hook=unique))

    def digest(self, value: object) -> str:
        return hashlib.sha256(self.dumps(value).encode("utf-8")).hexdigest()
