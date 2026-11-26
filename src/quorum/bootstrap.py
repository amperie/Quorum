"""Composition root: register framework schemas without domain imports in core."""
from quorum.core import contracts, engine, scheduler
from quorum.core.codec import Codec
from quorum.core.contracts import Phase, Record
from quorum.core.engine import Rejection
from quorum.core.registry import Registry


def core_registry() -> Registry:
    codec = Codec()
    for module in (contracts, scheduler, engine):
        for cls in vars(module).values():
            if (isinstance(cls, type) and issubclass(cls, Record)
                    and cls.__module__ == module.__name__):
                codec.register(cls)
    codec.register(Phase)
    registry = Registry(codec)
    registry.event("rejected", Rejection)
    return registry
