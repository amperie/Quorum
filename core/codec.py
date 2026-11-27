"""Canonical scientific JSON: no storage locators or wall-clock envelopes."""

from enum import Enum
from hashlib import sha256
import json

from pydantic import BaseModel


def normalize(value):
    if isinstance(value, BaseModel):
        return normalize(value.model_dump(mode="python"))
    if isinstance(value, Enum):
        return normalize(value.value)
    if isinstance(value, dict):
        if any(not isinstance(k, str) for k in value):
            raise ValueError("Canonical mapping keys must be strings")
        return {k: normalize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((normalize(v) for v in value), key=canonical)
    if value is None or type(value) in {str, int, float, bool}:
        return value
    raise ValueError("Unsupported canonical value")


def canonical(value):
    return json.dumps(normalize(value), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode()


def digest(value):
    return sha256(canonical(value)).hexdigest()
