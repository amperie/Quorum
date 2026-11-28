"""Declarative YAML/JSON configuration for the optional information-space layer."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from quorum.core.spaces import Route, Space, SpaceTopology, Transform


class SpaceConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class SpaceConfig(SpaceConfigModel):
    space_id: str
    kind: Literal["shared", "private", "world"] = "shared"
    readers: list[str] = Field(default_factory=list)
    writers: list[str] = Field(default_factory=list)
    system_write: bool = False


class TransformConfig(SpaceConfigModel):
    kind: Literal["identity", "delay", "redact"]
    delay_us: int = 0
    fields: list[str] = Field(default_factory=list)


class RouteConfig(SpaceConfigModel):
    route_id: str
    source: str
    destination: str
    version: int = 1
    kinds: list[str] = Field(default_factory=list)
    transforms: list[TransformConfig] = Field(default_factory=list)


class InformationSpaceConfig(SpaceConfigModel):
    spaces: list[SpaceConfig]
    routes: list[RouteConfig] = Field(default_factory=list)

    def topology(self) -> SpaceTopology:
        for space in self.spaces:
            if len(set(space.readers)) != len(space.readers) or len(set(space.writers)) != len(space.writers):
                raise ValueError("duplicate space member")
        for route in self.routes:
            if len(set(route.kinds)) != len(route.kinds):
                raise ValueError("duplicate route kind")
        return SpaceTopology(spaces=tuple(Space(space_id=s.space_id, kind=s.kind,
            readers=frozenset(s.readers), writers=frozenset(s.writers), system_write=s.system_write)
            for s in self.spaces), routes=tuple(Route(route_id=r.route_id, source=r.source,
            destination=r.destination, version=r.version, kinds=frozenset(r.kinds),
            transforms=tuple(Transform(kind=t.kind, delay_us=t.delay_us, fields=tuple(t.fields))
                             for t in r.transforms)) for r in self.routes))

    @model_validator(mode="after")
    def valid_topology(self) -> "InformationSpaceConfig":
        self.topology()
        return self
