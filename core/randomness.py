"""Counter-based SHA-256 streams; independent of Python RNG/library versions."""

from .codec import digest

ALGORITHM = "sha256-counter-v1"


class RandomStream:
    def __init__(self, *identity):
        self.identity, self.counter = identity, 0

    def randbelow(self, bound):
        if type(bound) is not int or bound <= 0 or bound > 2**256:
            raise ValueError("Invalid random bound")
        limit = 2**256 - 2**256 % bound
        while True:
            value = int(digest([ALGORITHM, self.identity, self.counter]), 16)
            self.counter += 1
            if value < limit:
                return value % bound


def actor_order(config, index):
    return sorted(config.actors, key=lambda a: (digest([config.seed, config.episode_seed, "ties", index, a]), a))
