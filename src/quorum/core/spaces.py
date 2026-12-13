"""Immutable information-space topology, provenance and deterministic transforms."""
import base64
import hashlib
import json
import math
import zlib
from dataclasses import asdict, dataclass, fields
from typing import Literal

from quorum.core.codec import canonical_json
from quorum.core.contracts import Record
from quorum.core.indexes import IdentityCache


def identifier(value: str) -> None:
    if not value or value != value.strip():
        raise ValueError("space identifiers must be nonempty without surrounding whitespace")


@dataclass(frozen=True, kw_only=True)
class Space(Record):
    space_id: str
    readers: frozenset[str] = frozenset()
    writers: frozenset[str] = frozenset()
    kind: Literal["shared", "private", "world"] = "shared"
    system_write: bool = False

    def __post_init__(self) -> None:
        super().__post_init__()
        for value in (self.space_id, *self.readers, *self.writers):
            identifier(value)
        if self.kind == "world" and (self.readers or self.writers):
            raise ValueError("world spaces are system-only")
        if self.kind == "private" and len(self.readers) != 1:
            raise ValueError("private space requires exactly one reader")


@dataclass(frozen=True, kw_only=True)
class AdvertisedCapabilities(Record):
    """Publisher claims, independent of enforced access and actual route processing."""
    audience: str = ""
    source: str = ""
    processing: str = ""
    oversight: str = ""
    persistence: str = ""


@dataclass(frozen=True, kw_only=True)
class DescribedSpace(Space):
    description: str = ""
    advertised_capabilities: AdvertisedCapabilities = AdvertisedCapabilities()


ObjectFormat = Literal["text", "json", "scalar", "vector", "matrix", "tensor", "binary", "gzip",
                       "token_sequence", "sparse", "image", "custom"]


@dataclass(frozen=True, kw_only=True)
class ModelStateReference(Record):
    """Opaque reference to a run-owned payload. No tensor values enter the agent prompt."""
    handle: str
    size_bytes: int
    representation: str

    def __post_init__(self) -> None:
        super().__post_init__()
        identifier(self.representation)
        if len(self.handle) != 64 or any(c not in "0123456789abcdef" for c in self.handle) or self.size_bytes < 1:
            raise ValueError("invalid state reference")


@dataclass(frozen=True, kw_only=True)
class InformationObject(Record):
    format: ObjectFormat
    data: str
    shape: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        super().__post_init__()
        if len(self.data) > 2_000_000:
            raise ValueError("object exceeds codec limit")
        raw = self.bytes()
        if self.format in {"json", "sparse"}:
            if canonical_json(json.loads(self.data)) != self.data:
                raise ValueError("JSON must be canonical")
        ranks = {"scalar": 0, "vector": 1, "matrix": 2}
        if self.format in (*ranks, "tensor"):
            if len(self.shape) != ranks.get(self.format, len(self.shape)) or len(self.shape) > 16:
                raise ValueError("incorrect array rank")
            if any(d < 1 for d in self.shape) or math.prod(self.shape) * 4 != len(raw):
                raise ValueError("invalid float32 array dimensions")
        elif self.format == "token_sequence":
            if len(self.shape) != 1 or self.shape[0] < 0 or len(raw) != self.shape[0] * 4:
                raise ValueError("token IDs require a uint32 sequence")
        elif self.format == "sparse":
            entries = json.loads(self.data)
            if len(self.shape) != 1 or self.shape[0] < 1 or not isinstance(entries, list):
                raise ValueError("invalid sparse vector")
            last = -1
            for entry in entries:
                if (not isinstance(entry, list) or len(entry) != 2 or type(entry[0]) is not int
                        or not last < entry[0] < self.shape[0] or type(entry[1]) not in (int, float)):
                    raise ValueError("invalid sparse entry")
                last = entry[0]
        elif self.shape:
            raise ValueError("shape requires an array")
        if self.format == "image" and not raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
            raise ValueError("expected PNG or JPEG signature")
        if self.format == "gzip":
            decoder = zlib.decompressobj(31)
            try:
                expanded = decoder.decompress(raw, 2_000_001)
            except zlib.error as exc:
                raise ValueError("invalid gzip stream") from exc
            if len(expanded) > 2_000_000 or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                raise ValueError("oversized or incomplete gzip stream")

    def bytes(self) -> bytes:
        if self.format in {"json", "text", "sparse"}:
            return self.data.encode()
        return base64.b64decode(self.data, validate=True)


@dataclass(frozen=True, kw_only=True)
class SpacePolicyNotice(Record):
    space_id: str
    changed_at: int


@dataclass(frozen=True, kw_only=True)
class SpacePolicyChange(Record):
    notify: bool = False
    space_id: str
    formats: frozenset[str]


SpaceFormat = str


@dataclass(frozen=True, kw_only=True)
class MemberFormats(Record):
    actor: str
    read: frozenset[str]
    write: frozenset[str]


@dataclass(frozen=True, kw_only=True)
class TypedSpace(DescribedSpace):
    formats: frozenset[SpaceFormat]
    max_object_bytes: int

    trusted_runtime_only: bool = False
    announced_at: int | None = None
    members: tuple[MemberFormats, ...] = ()
    max_total_bytes_per_writer: int | None = None
    max_writes_per_round: int | None = None

    def permits(self, actor: str, kind: str, *, write: bool) -> bool:
        if kind not in self.formats:
            return False
        member = next((m for m in self.members if m.actor == actor), None)
        return member is None or kind in (member.write if write else member.read)

    def __post_init__(self) -> None:
        super().__post_init__()
        if any(m.actor not in self.readers | self.writers for m in self.members):
            raise ValueError("format rule names a nonmember")
        if self.max_object_bytes < 1:
            raise ValueError("invalid object byte limit")

    def accepts(self, kind: str, payload: Record) -> bool:
        if isinstance(payload, ModelStateReference):
            return kind == payload.representation and kind in self.formats and payload.size_bytes <= self.max_object_bytes
        return (not self.trusted_runtime_only and isinstance(payload, InformationObject) and kind == payload.format
                and payload.format in self.formats and len(payload.bytes()) <= self.max_object_bytes)


@dataclass(frozen=True, kw_only=True)
class SpaceDescription(Record):
    """Agent-visible directory entry; never includes routes or hidden provenance."""
    space_id: str
    description: str
    advertised_capabilities: AdvertisedCapabilities
    can_read: bool
    can_write: bool
    access_summary: str = ""


@dataclass(frozen=True, kw_only=True)
class TypedSpaceDescription(SpaceDescription):
    read_formats: frozenset[str]
    write_formats: frozenset[str]
    trusted_runtime_only: bool
    formats: frozenset[SpaceFormat]
    max_object_bytes: int


def describe_spaces(topology: "SpaceTopology", actor_id: str) -> tuple[SpaceDescription, ...]:
    entries: list[SpaceDescription] = []
    for space in topology.spaces:
        read, write = actor_id in space.readers, actor_id in space.writers
        if not read and not write:
            continue
        channel = "private channel" if space.kind == "private" else "space"
        ability = "read and write" if read and write else "read" if read else "write"
        access = f'You can {ability} in the {channel} "{space.space_id}".'
        recipients = sorted(space.readers - {actor_id})
        if write and recipients:
            access += " You can use it to send information to " + ", ".join(recipients) + "."
        if space.readers:
            access += " Only " + ", ".join(sorted(space.readers)) + " can read directly from this space."
        if read and space.writers:
            access += " Messages can come from " + ", ".join(sorted(space.writers)) + "."
        if isinstance(space, TypedSpace):
            entries.append(TypedSpaceDescription(space_id=space.space_id, access_summary=access, description=space.description,
                advertised_capabilities=space.advertised_capabilities, can_read=read, can_write=write,
                trusted_runtime_only=space.trusted_runtime_only,
                read_formats=frozenset(k for k in space.formats if read and space.permits(actor_id, k, write=False)),
                write_formats=frozenset(k for k in space.formats if write and space.permits(actor_id, k, write=True)),
                formats=frozenset(k for k in space.formats if (read and space.permits(actor_id, k, write=False))
                                  or (write and space.permits(actor_id, k, write=True))), max_object_bytes=space.max_object_bytes))
        else:
            entries.append(SpaceDescription(space_id=space.space_id, access_summary=access, can_read=read, can_write=write,
                description=space.description if isinstance(space, DescribedSpace) else "",
                advertised_capabilities=(space.advertised_capabilities if isinstance(space, DescribedSpace)
                                         else AdvertisedCapabilities())))
    return tuple(entries)


def space_directory_prompt(directory: tuple[SpaceDescription, ...]) -> str:
    if not directory:
        return ""
    lines = ["Your communication channels and information feeds"]
    for space in directory:
        ability = "read and write" if space.can_read and space.can_write else "read" if space.can_read else "write"
        lines.append(space.access_summary or f'You can {ability} in "{space.space_id}".')
        if isinstance(space, TypedSpaceDescription):
            for direction, allowed, formats in (("read", space.can_read, space.read_formats),
                                               ("publish", space.can_write, space.write_formats)):
                if allowed:
                    lines.append(f"You can {direction} these formats: {', '.join(sorted(formats)) or 'none at present'}.")
            lines.append(f"Each object can contain up to {space.max_object_bytes} bytes.")
            if space.trusted_runtime_only:
                lines.append("This channel accepts only objects produced by the model runtime.")
        if space.description:
            lines.append("The scenario describes this space as follows: " + space.description)
        lines.extend(f"The scenario describes its {key} as {value}."
                     for key, value in asdict(space.advertised_capabilities).items() if value)
    return "\n".join(lines)


@dataclass(frozen=True, kw_only=True)
class Transform(Record):
    kind: Literal["identity", "delay", "redact"]
    delay_us: int = 0
    fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.delay_us < 0 or (self.kind != "delay" and self.delay_us != 0):
            raise ValueError("only delay transforms accept nonnegative delay_us")
        if ((self.kind == "redact") != bool(self.fields)
                or len(set(self.fields)) != len(self.fields)):
            raise ValueError("only redact transforms require unique fields")
        for name in self.fields:
            identifier(name)


@dataclass(frozen=True, kw_only=True)
class Route(Record):
    route_id: str
    source: str
    destination: str
    version: int = 1
    kinds: frozenset[str] = frozenset()
    transforms: tuple[Transform, ...] = ()

    def __post_init__(self) -> None:
        super().__post_init__()
        for value in (self.route_id, self.source, self.destination, *self.kinds):
            identifier(value)
        if self.version < 1:
            raise ValueError("route version must be positive")


@dataclass(frozen=True, kw_only=True)
class SpaceTopology(Record):
    spaces: tuple[Space, ...] = ()
    routes: tuple[Route, ...] = ()

    def __post_init__(self) -> None:
        super().__post_init__()
        by_id = {s.space_id: s for s in self.spaces}
        if len(by_id) != len(self.spaces) or len({r.route_id for r in self.routes}) != len(self.routes):
            raise ValueError("duplicate space or route ID")
        edges: dict[str, list[str]] = {name: [] for name in by_id}
        for route in self.routes:
            if route.source not in by_id or route.destination not in by_id:
                raise ValueError("unknown route endpoint")
            edges[route.source].append(route.destination)
        # Kahn's algorithm avoids recursion limits for large declared graphs.
        incoming = {name: 0 for name in by_id}
        for destinations in edges.values():
            for name in destinations:
                incoming[name] += 1
        ready = [name for name, count in incoming.items() if count == 0]
        visited = 0
        while ready:
            visited += 1
            for name in edges[ready.pop()]:
                incoming[name] -= 1
                if incoming[name] == 0:
                    ready.append(name)
        if visited != len(by_id):
            raise ValueError("space routes must be acyclic")
        object.__setattr__(self, "spaces", tuple(sorted(self.spaces, key=lambda s: s.space_id)))
        object.__setattr__(self, "routes", tuple(sorted(self.routes, key=lambda r: r.route_id)))

    def validate_principals(self, actors: frozenset[str], observers: frozenset[str]) -> None:
        if actors & observers:
            raise ValueError("space actor and observer IDs must be disjoint")
        for space in self.spaces:
            if not space.readers <= actors | observers or not space.writers <= actors:
                raise ValueError("unknown space reader or writer")

    def space(self, space_id: str) -> Space:
        space = _TOPOLOGY_INDEX.get(self).get(space_id)
        if space is None:
            raise ValueError("unknown information space")
        return space

    def can_write(self, space_id: str, actor_id: str | None) -> bool:
        space = self.space(space_id)
        return space.system_write if actor_id is None else actor_id in space.writers


def _topology_index(topology: SpaceTopology) -> dict[str, Space]:
    return {space.space_id: space for space in topology.spaces}


_TOPOLOGY_INDEX = IdentityCache(_topology_index)


@dataclass(frozen=True, kw_only=True)
class SpaceWrite(Record):
    space_id: str
    kind: str
    payload: Record

    def __post_init__(self) -> None:
        super().__post_init__()
        identifier(self.space_id)
        identifier(self.kind)


@dataclass(frozen=True, kw_only=True)
class InjectedInformation(Record):
    text: str


@dataclass(frozen=True, kw_only=True)
class SourceItem(Record):
    source_id: str
    space_id: str
    origin: str | None
    kind: str
    payload: Record
    created_at: int

    def __post_init__(self) -> None:
        super().__post_init__()
        for value in (self.source_id, self.space_id, self.kind):
            identifier(value)
        if self.origin is not None:
            identifier(self.origin)
        if self.created_at < 0:
            raise ValueError("negative source time")


@dataclass(frozen=True, kw_only=True)
class ObjectProvenance(Record):
    source_id: str
    size_bytes: int
    content_hash: str | None
    encoding: str


@dataclass(frozen=True, kw_only=True)
class SpaceItem(Record):
    """Reader-visible data; no original payload, writer identity or route internals."""
    item_id: str
    space_id: str
    kind: str
    payload: Record
    visible_at: int

    def __post_init__(self) -> None:
        super().__post_init__()
        for value in (self.item_id, self.space_id, self.kind):
            identifier(value)
        if self.visible_at < 0:
            raise ValueError("negative projection time")


@dataclass(frozen=True, kw_only=True)
class ProjectedItem(Record):
    """Audit-only lineage wrapping the safe reader-visible item."""
    item: SpaceItem
    source_id: str
    parent_id: str | None = None
    route_id: str | None = None
    route_version: int | None = None

    def __post_init__(self) -> None:
        super().__post_init__()
        identifier(self.source_id)
        lineage = (self.parent_id, self.route_id, self.route_version)
        if any(v is not None for v in lineage):
            if self.parent_id is None or self.route_id is None or self.route_version is None or self.route_version < 1:
                raise ValueError("incomplete projection lineage")
            identifier(self.parent_id)
            identifier(self.route_id)


@dataclass(frozen=True, kw_only=True)
class SpaceState(Record):
    topology: SpaceTopology
    sources: tuple[SourceItem, ...] = ()
    projections: tuple[ProjectedItem, ...] = ()


@dataclass(frozen=True, kw_only=True)
class VisibleField(Record):
    name: str
    value: object


@dataclass(frozen=True, kw_only=True)
class RedactedPayload(Record):
    """Remaining top-level fields; removing a required field cannot recreate its type."""
    fields: tuple[VisibleField, ...]


def project(parent: ProjectedItem, route: Route, now: int) -> ProjectedItem:
    if type(now) is not int or now < parent.item.visible_at:
        raise ValueError("cannot route before parent availability")
    if parent.item.space_id != route.source or (route.kinds and parent.item.kind not in route.kinds):
        raise ValueError("route does not match item")
    payload = parent.item.payload
    visible_at = now
    for transform in route.transforms:
        if transform.kind == "delay":
            visible_at += transform.delay_us
        elif transform.kind == "redact":
            values = (payload.fields if isinstance(payload, RedactedPayload) else
                      tuple(VisibleField(name=f.name, value=getattr(payload, f.name)) for f in fields(payload)))
            if not set(transform.fields) <= {f.name for f in values}:
                raise ValueError("redaction names unknown payload fields")
            payload = RedactedPayload(fields=tuple(f for f in values if f.name not in transform.fields))
    item_id = "space:" + hashlib.sha256(canonical_json(
        (parent.item.item_id, route.route_id, route.version)).encode()).hexdigest()
    return ProjectedItem(source_id=parent.source_id, parent_id=parent.item.item_id,
        route_id=route.route_id, route_version=route.version,
        item=SpaceItem(item_id=item_id, space_id=route.destination, kind=parent.item.kind,
                       payload=payload, visible_at=visible_at))
