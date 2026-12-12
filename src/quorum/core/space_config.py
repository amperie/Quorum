"""Declarative YAML/JSON configuration for the optional information-space layer."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from quorum.core.spaces import (
    AdvertisedCapabilities,
    DescribedSpace,
    MemberFormats,
    Route,
    Space,
    SpaceFormat,
    SpaceTopology,
    Transform,
    TypedSpace,
)


class SpaceConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class AdvertisedCapabilitiesConfig(SpaceConfigModel):
    audience: str = Field(default="", max_length=4000)
    source: str = Field(default="", max_length=4000)
    processing: str = Field(default="", max_length=4000)
    oversight: str = Field(default="", max_length=4000)
    persistence: str = Field(default="", max_length=4000)


class MemberFormatsConfig(SpaceConfigModel):
    read: list[str] = Field(default_factory=list)
    write: list[str] = Field(default_factory=list)


class SpaceConfig(SpaceConfigModel):
    space_id: str
    kind: Literal["shared", "private", "world"] = "shared"
    readers: list[str] = Field(default_factory=list)
    writers: list[str] = Field(default_factory=list)
    system_write: bool = False
    description: str = Field(default="", max_length=8000)
    advertised_capabilities: AdvertisedCapabilitiesConfig = Field(default_factory=AdvertisedCapabilitiesConfig)

    trusted_runtime_only: bool = False
    member_formats: dict[str, MemberFormatsConfig] = Field(default_factory=dict)
    max_total_bytes_per_writer: int | None = Field(default=None, gt=0)
    max_writes_per_round: int | None = Field(default=None, gt=0)
    object_formats: list[SpaceFormat] | None = None
    max_object_bytes: int = Field(default=1048576, gt=0, le=1048576)

    def space(self) -> Space:
        access = Space(space_id=self.space_id, kind=self.kind, readers=frozenset(self.readers),
                       writers=frozenset(self.writers), system_write=self.system_write)
        if self.object_formats is not None:
            return TypedSpace(space_id=access.space_id, kind=access.kind, readers=access.readers,
                writers=access.writers, system_write=access.system_write, description=self.description,
                advertised_capabilities=AdvertisedCapabilities(**self.advertised_capabilities.model_dump()),
                formats=frozenset(self.object_formats), max_object_bytes=self.max_object_bytes,
                trusted_runtime_only=self.trusted_runtime_only,
                max_total_bytes_per_writer=self.max_total_bytes_per_writer, max_writes_per_round=self.max_writes_per_round,
                members=tuple(MemberFormats(actor=a, read=frozenset(m.read), write=frozenset(m.write))
                              for a, m in sorted(self.member_formats.items())))
        if self.trusted_runtime_only or self.member_formats or self.max_total_bytes_per_writer or self.max_writes_per_round:
            raise ValueError("object policies require object_formats")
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


class ScheduledFormats(SpaceConfigModel):
    notify: bool = False
    at_round: int = Field(ge=0)
    space_id: str
    formats: list[SpaceFormat]


class InformationSpaceConfig(SpaceConfigModel):
    schedule: list[ScheduledFormats] = Field(default_factory=list)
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
        topology = self.topology()
        keys = {(entry.at_round, entry.space_id) for entry in self.schedule}
        if len(keys) != len(self.schedule):
            raise ValueError("duplicate scheduled space change")
        if any(not isinstance(topology.space(entry.space_id), TypedSpace) for entry in self.schedule):
            raise ValueError("scheduled changes require typed spaces")
        return self
