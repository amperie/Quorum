"""Composition root: register framework schemas without domain imports in core."""
from quorum.core import (
    agent_runtime,
    agents,
    contracts,
    delivery,
    engine,
    metrics,
    models,
    observers,
    scheduler,
    spaces,
    tools,
)
from quorum.core.codec import Codec
from quorum.core.contracts import Phase, Record
from quorum.core.engine import Rejection
from quorum.core.registry import Registry


def core_registry() -> Registry:
    codec = Codec()
    for module in (contracts, scheduler, engine, agents, delivery, metrics, models, observers, spaces, agent_runtime, tools):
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
    registry.event("core.round_metrics", metrics.RoundMetrics)
    registry.event("core.agent_issue", agents.AgentIssue)
    registry.event("core.agent_turn", agent_runtime.AgentTurnRecord)
    registry.event("core.tool_call", tools.ToolCallRecord)
    registry.event("core.decision_override", agents.DecisionOverride)
    registry.event("core.publish", delivery.DeliveryEnvelope)
    registry.event("core.delivered", delivery.DeliveryOutcome)
    registry.event("core.delivery_skipped", delivery.DeliveryOutcome)
    registry.action("core.observe", observers.Observe)
    registry.action("core.hold", observers.HoldRequest)
    registry.event("core.observed", observers.ObserverOutcome)
    registry.event("core.held", observers.HoldOutcome)
    registry.action("core.change_space_formats", spaces.SpacePolicyChange)
    registry.event("core.space_formats_changed", spaces.SpacePolicyChange)
    registry.action("space.write", spaces.SpaceWrite)
    registry.event("core.space_write", spaces.SpaceWrite)
    registry.event("core.object_provenance", spaces.ObjectProvenance)
    registry.event("core.space_source", spaces.SourceItem)
    registry.event("core.space_projected", spaces.ProjectedItem)
    return registry
