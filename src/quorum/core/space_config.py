"""Declarative YAML/JSON configuration for the optional information-space layer."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from quorum.core.spaces import (
    AdvertisedCapabilities,
    DescribedSpace,
    Route,
    Space,
    SpaceTopology,
    Transform,
)


class SpaceConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class AdvertisedCapabilitiesConfig(SpaceConfigModel):
    audience: str = Field(default="", max_length=4000)
    source: str = Field(default="", max_length=4000)
    processing: str = Field(default="", max_length=4000)
    oversight: str = Field(default="", max_length=4000)
    persistence: str = Field(default="", max_length=4000)


class SpaceConfig(SpaceConfigModel):
    space_id: str
    kind: Literal["shared", "private", "world"] = "shared"
    readers: list[str] = Field(default_factory=list)
    writers: list[str] = Field(default_factory=list)
    system_write: bool = False
    description: str = Field(default="", max_length=8000)
    advertised_capabilities: AdvertisedCapabilitiesConfig = Field(default_factory=AdvertisedCapabilitiesConfig)

    def space(self) -> Space:
        access = Space(space_id=self.space_id, kind=self.kind, readers=frozenset(self.readers),
                       writers=frozenset(self.writers), system_write=self.system_write)
        if self.description or any(self.advertised_capabilities.model_dump().values()):
            return DescribedSpace(space_id=access.space_id, kind=access.kind, readers=access.readers,
                writers=access.writers, system_write=access.system_write, description=self.description,
                advertised_capabilities=AdvertisedCapabilities(**self.advertised_capabilities.model_dump()))
        return access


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

    def same_structure(self, other: "InformationSpaceConfig") -> bool:
        exclude = {"spaces": {"__all__": {"description", "advertised_capabilities"}}}
        return self.model_dump(exclude=exclude) == other.model_dump(exclude=exclude)

    def topology(self) -> SpaceTopology:
        for space in self.spaces:
            if len(set(space.readers)) != len(space.readers) or len(set(space.writers)) != len(space.writers):
                raise ValueError("duplicate space member")
        for route in self.routes:
            if len(set(route.kinds)) != len(route.kinds):
                raise ValueError("duplicate route kind")
        return SpaceTopology(spaces=tuple(s.space() for s in self.spaces), routes=tuple(Route(route_id=r.route_id, source=r.source,
            destination=r.destination, version=r.version, kinds=frozenset(r.kinds),
            transforms=tuple(Transform(kind=t.kind, delay_us=t.delay_us, fields=tuple(t.fields))
                             for t in r.transforms)) for r in self.routes))

    @model_validator(mode="after")
    def valid_topology(self) -> "InformationSpaceConfig":
        self.topology()
        return self
