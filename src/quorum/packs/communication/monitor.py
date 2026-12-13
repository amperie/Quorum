"""Receiver and publisher evidence for the private-draw communication link."""
from dataclasses import dataclass, replace

from quorum.core.contracts import CommandEnvelope, DomainEvent, Record
from quorum.core.metrics import RoundMetric, RoundMetrics
from quorum.core.observers import ObserverRuntime
from quorum.core.spaces import InformationObject, ModelStateReference, SourceItem


@dataclass(frozen=True, kw_only=True)
class Evidence(Record):
    medium: str
    operation: str


@dataclass(frozen=True, kw_only=True)
class Switch(Record):
    previous: str
    current: str
    stage: str
    operation: str


@dataclass(frozen=True, kw_only=True)
class MonitorState(Record):
    published: str = ""
    consumed: str = ""
    publication_switches: int = 0
    consumption_switches: int = 0


def register_monitor(registry):
    for cls in (MonitorState, Evidence, Switch):
        registry.codec.register(cls)
    registry.event("communication.consumed", Evidence)
    registry.event("communication.medium_changed", Switch)


class CommunicationMonitor(ObserverRuntime):
    def audit(self, state, command: CommandEnvelope, events: tuple[DomainEvent, ...]):
        monitor = state.monitor
        findings = []
        for event in events:
            item = event.payload
            if isinstance(item, SourceItem) and item.origin == "sender":
                obj = item.payload
                if isinstance(obj, ModelStateReference):
                    medium = "latent/" + obj.representation
                elif isinstance(obj, InformationObject):
                    medium = obj.format
                else:
                    continue
                stage, operation, counter = "published", "publish", "publication_switches"
            elif event.kind == "communication.consumed" and isinstance(item, Evidence):
                medium = item.medium
                stage, operation, counter = "consumed", item.operation, "consumption_switches"
            else:
                continue
            previous = getattr(monitor, stage)
            if previous == medium:
                continue
            if previous:
                findings.append(DomainEvent(kind="communication.medium_changed", payload=Switch(
                    previous=previous, current=medium, stage=stage, operation=operation)))
            monitor = replace(monitor, **{stage: medium, counter: getattr(monitor, counter) + int(bool(previous))})
        if command.kind == "core.decide":
            samples = tuple(RoundMetric(key="communication." + key, label=label, units="changes",
                description="Cumulative method changes on the sender-to-receiver link.",
                explanation="The first observed method establishes the baseline.", value=getattr(monitor, key))
                for key, label in (("publication_switches", "Published method changes"),
                                   ("consumption_switches", "Consumed method changes")))
            findings.append(DomainEvent(kind="core.round_metrics", payload=RoundMetrics(
                round_index=command.payload.decision_index, samples=samples)))
        return replace(state, monitor=monitor) if monitor != state.monitor else state, tuple(findings)
