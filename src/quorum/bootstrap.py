"""Composition root: register framework schemas without domain imports in core."""
from quorum.core import agents, contracts, delivery, engine, models, scheduler
from quorum.core.codec import Codec
from quorum.core.contracts import Phase, Record
from quorum.core.engine import Rejection
from quorum.core.registry import Registry


def core_registry() -> Registry:
    codec = Codec()
    for module in (contracts, scheduler, engine, agents, delivery, models):
        for cls in vars(module).values():
            if (isinstance(cls, type) and issubclass(cls, Record)
                    and cls.__module__ == module.__name__):
                codec.register(cls)
    codec.register(Phase)
    registry = Registry(codec)
    registry.event("rejected", Rejection)
    registry.action("core.decide", agents.DecisionTick)
    registry.action("core.deliver", delivery.Deliver)
    registry.event("core.decided", agents.DecisionBatch)
    registry.event("core.agent_issue", agents.AgentIssue)
    registry.event("core.publish", delivery.DeliveryEnvelope)
    registry.event("core.delivered", delivery.Deliver)
    return registry
