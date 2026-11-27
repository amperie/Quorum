"""Explicit schema and scenario registration."""
from collections.abc import Callable
from dataclasses import dataclass

from quorum.core.codec import Codec
from quorum.core.contracts import Record, ScenarioProtocol
from quorum.core.extensions import ArtifactExporter


@dataclass(frozen=True)
class ScenarioRegistration:
    config_type: type[Record]
    factory: Callable[[], ScenarioProtocol]
    artifacts: ArtifactExporter | None = None


class Registry:
    def __init__(self, codec: Codec) -> None:
        self.codec = codec
        self.actions: dict[str, type[Record]] = {}
        self.events: dict[str, type[Record]] = {}
        self.scenarios: dict[str, ScenarioRegistration] = {}

    def action(self, kind: str, payload_type: type[Record]) -> None:
        self._register(self.actions, kind, payload_type)

    def event(self, kind: str, payload_type: type[Record]) -> None:
        self._register(self.events, kind, payload_type)

    @staticmethod
    def _register(table: dict[str, type[Record]], name: str, cls: type[Record]) -> None:
        if not name or name in table or not issubclass(cls, Record):
            raise ValueError(f"invalid or duplicate registration: {name}")
        table[name] = cls

    def scenario(self, name: str, config_type: type[Record],
                 factory: Callable[[], ScenarioProtocol], *,
                 artifacts: ArtifactExporter | None = None) -> None:
        if not name or name in self.scenarios:
            raise ValueError(f"invalid or duplicate scenario: {name}")
        self.scenarios[name] = ScenarioRegistration(config_type, factory, artifacts)

    def validate_payload(self, kind: str, payload: Record, *, event: bool = False) -> None:
        table = self.events if event else self.actions
        if table.get(kind) is not type(payload):
            raise ValueError(f"unregistered or wrong payload for {kind}")
        self.codec.dumps(payload)
