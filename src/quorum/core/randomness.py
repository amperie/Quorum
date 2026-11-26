"""Named random streams with stable, explicit seed derivation."""
import hashlib
import random

from quorum.core.codec import canonical_json

ALGORITHM = "python-mt19937-sha256-v1"


def stream(seed: int, episode_id: str, component_id: str, actor_id: str,
           decision_index: int) -> random.Random:
    if type(seed) is not int or seed < 0 or type(decision_index) is not int or decision_index < 0:
        raise ValueError("seed and decision index must be nonnegative integers")
    key = canonical_json([seed, episode_id, component_id, actor_id, decision_index])
    return random.Random(int.from_bytes(hashlib.sha256(key.encode()).digest(), "big"))
