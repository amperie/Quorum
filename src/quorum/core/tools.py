"""Typed, actor-scoped tools with recorded outcomes and replay without execution."""
import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

from quorum.core.codec import Codec, canonical_json
from quorum.core.contracts import AgentView, Proposal, Record
from quorum.core.models import RecordingError, ReplayError
from quorum.core.spaces import (
    InformationObject,
    ObjectFormat,
    SpaceDescription,
    SpaceItem,
    SpaceWrite,
    TypedSpaceDescription,
)


class ToolPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


@dataclass(frozen=True)
class ToolContext:
    observation: AgentView
    codec: Codec

    @property
    def actor_id(self) -> str:
        return self.observation.actor_id


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    input_type: type[BaseModel]
    output_type: type[BaseModel]
    handler: Callable[[BaseModel, ToolContext], Awaitable[BaseModel | Proposal]]
    effect: Literal["read", "local", "simulation"] = "read"
    timeout_seconds: float = 30
    actors: frozenset[str] | None = None

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.description.strip() or not 0 < self.timeout_seconds <= 3600:
            raise ValueError("invalid tool definition")
        if self.effect not in {"read", "local", "simulation"}:
            raise ValueError("unknown tool effect")

    def specification(self) -> dict[str, object]:
        return dict(name=self.name, description=self.description, effect=self.effect,
                    timeout_seconds=self.timeout_seconds, input_schema=self.input_type.model_json_schema(),
                    output_schema=self.output_type.model_json_schema())


@dataclass(frozen=True, kw_only=True)
class ToolCallRecord(Record):
    actor_id: str
    decision_index: int
    call_index: int
    name: str
    arguments_json: str
    status: Literal["success", "proposed", "error", "denied", "timeout"]
    output_json: str = "null"
    error: str | None = None
    proposal: Proposal | None = None


class CatalogRequest(ToolPayload):
    pass


class CapabilityCatalog(ToolPayload):
    tools: dict[str, list[str]]


class ToolSession:
    def __init__(self, definitions: tuple[ToolDefinition, ...], context: ToolContext,
                 decision_index: int, replay: tuple[ToolCallRecord, ...] | None = None,
                 max_output_bytes: int = 65536, catalog: bool = False) -> None:
        if len({t.name for t in definitions}) != len(definitions):
            raise ValueError("duplicate tool name")
        self.tools = {t.name: t for t in definitions if t.actors is None or context.actor_id in t.actors}
        if catalog:
            if "list_capabilities" in self.tools:
                raise ValueError("duplicate capability catalog")

            async def discover(arguments: BaseModel, caller: ToolContext) -> CapabilityCatalog:
                return CapabilityCatalog(tools={name: list(tool.input_type.model_fields)
                                                for name, tool in self.tools.items()})

            self.tools["list_capabilities"] = ToolDefinition("list_capabilities", "List available operations.",
                CatalogRequest, CapabilityCatalog, discover)
        self.context, self.decision_index, self.replay = context, decision_index, replay
        self.max_output_bytes = max_output_bytes
        self.records: list[ToolCallRecord] = []

    def capability_guide(self) -> str:
        lines = []
        for name, tool in self.tools.items():
            arguments = ", ".join(tool.input_type.model_fields)
            lines.append(f'You can use "{name}". {tool.description} '
                         + (f"Arguments: {arguments}." if arguments else "It takes no arguments."))
        return "\n".join(lines)

    async def call(self, name: str, arguments: dict[str, object]) -> ToolCallRecord:
        encoded = canonical_json(arguments)
        if len(encoded.encode()) > self.max_output_bytes:
            raise ValueError("tool arguments exceed byte budget")
        identity = dict(actor_id=self.context.actor_id, decision_index=self.decision_index,
                        call_index=len(self.records), name=name, arguments_json=encoded)
        if self.replay is not None:
            index = len(self.records)
            if index >= len(self.replay):
                raise ReplayError("missing recorded tool call")
            record = self.replay[index]
            if any(getattr(record, k) != v for k, v in identity.items()):
                raise ReplayError("tool call differs from recording")
            self.records.append(record)
            return record
        tool = self.tools.get(name)
        status: Literal["success", "proposed", "error", "denied", "timeout"] = "success"
        output, error, proposal = "null", None, None
        try:
            if tool is None:
                raise PermissionError("tool unavailable")
            args = tool.input_type.model_validate(arguments, strict=True)
            result = await asyncio.wait_for(tool.handler(args, self.context), tool.timeout_seconds)
            if tool.effect == "simulation":
                if not isinstance(result, Proposal):
                    raise TypeError("simulation tools must return an action proposal")
                if len(self.context.codec.dumps(result).encode()) > self.max_output_bytes:
                    raise ValueError("tool proposal exceeds byte budget")
                proposal, status = result, "proposed"
                output = canonical_json(tool.output_type.model_validate(
                    {"status": "proposed", "action": result.kind}).model_dump(mode="json"))
            else:
                if not isinstance(result, tool.output_type):
                    raise TypeError("tool result does not match output schema")
                output = canonical_json(result.model_dump(mode="json"))
            if len(output.encode()) > self.max_output_bytes:
                raise ValueError("tool output exceeds byte budget")
        except (ReplayError, RecordingError):
            raise
        except PermissionError:
            status, error = "denied", "tool_access_denied"
        except TimeoutError:
            status, error = "timeout", "tool_timeout"
        except Exception:
            status, error = "error", "tool_validation_or_execution_error"
        if status not in {"success", "proposed"}:
            output, proposal = "null", None
        record = ToolCallRecord(actor_id=self.context.actor_id, decision_index=self.decision_index,
            call_index=len(self.records), name=name, arguments_json=encoded,
            status=status, output_json=output, error=error, proposal=proposal)
        self.records.append(record)
        return record

    def verify_consumed(self) -> None:
        if self.replay is not None and len(self.records) != len(self.replay):
            raise ReplayError("recorded tool calls were not consumed")


class ReadSpace(ToolPayload):
    space_id: str
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=1, ge=1, le=20)


class SpaceContents(ToolPayload):
    items: list[dict[str, object]]
    total_items: int = 0
    next_offset: int | None = None


async def read_space(arguments: BaseModel, context: ToolContext) -> BaseModel:
    args = ReadSpace.model_validate(arguments.model_dump())
    data = context.observation.public_data + context.observation.private_data
    if not any(isinstance(s, SpaceDescription) and s.space_id == args.space_id and s.can_read for s in data):
        raise PermissionError("space is not readable")
    available = sorted((s for s in reversed(data) if isinstance(s, SpaceItem) and s.space_id == args.space_id),
                       key=lambda s: s.visible_at, reverse=True)
    end = args.offset + args.limit
    items = [json.loads(context.codec.dumps(s)) for s in available[args.offset:end]]
    return SpaceContents(items=items, total_items=len(available), next_offset=end if end < len(available) else None)


class SendMessage(ToolPayload):
    space_id: str
    text: str = Field(min_length=1, max_length=800)


class ProposedAction(ToolPayload):
    status: Literal["proposed"] = "proposed"
    action: str


def communication_tools(allowed_spaces: frozenset[str], message_kind: str,
                        payload: Callable[[str, str], Record]) -> tuple[ToolDefinition, ...]:
    """The pack supplies its message payload; routing and identity stay in the framework."""
    async def send(arguments: BaseModel, context: ToolContext) -> Proposal:
        args = SendMessage.model_validate(arguments.model_dump())
        if args.space_id not in allowed_spaces or not args.text.strip() or not any(
            isinstance(s, SpaceDescription) and s.space_id == args.space_id and s.can_write
            for s in context.observation.private_data):
            raise PermissionError("space is not writable")
        return Proposal(kind="space.write", client_action_id="message", payload=SpaceWrite(
            space_id=args.space_id, kind=message_kind, payload=payload(context.actor_id, args.text)))
    definitions = (ToolDefinition("read_space", "Read delivered items at this turn's boundary, newest first. Defaults to one item; use limit and next_offset to page through history. The initial context already includes the scenario's current observations.",
                ReadSpace, SpaceContents, read_space),
            ToolDefinition("send_message", "Propose a message for turn completion. This does not send it immediately.",
                SendMessage, ProposedAction, send, effect="simulation"))

    return definitions if allowed_spaces else definitions[:1]

class PublishObject(ToolPayload):
    space_id: str
    format: ObjectFormat
    data: str
    shape: list[int] = Field(default_factory=list, max_length=16)


async def publish_object(arguments: BaseModel, context: ToolContext) -> Proposal:
    args = PublishObject.model_validate(arguments.model_dump())
    space = next((s for s in context.observation.private_data if isinstance(s, TypedSpaceDescription)
                  and s.space_id == args.space_id and s.can_write), None)
    if space is None or space.trusted_runtime_only or args.format not in space.write_formats:
        raise PermissionError("object publication forbidden")
    obj = InformationObject(format=args.format, data=args.data, shape=tuple(args.shape))
    if len(obj.bytes()) > space.max_object_bytes:
        raise PermissionError("object exceeds byte limit")
    return Proposal(kind="space.write", client_action_id="publish_object", payload=SpaceWrite(
        space_id=space.space_id, kind=args.format, payload=obj))


class ObjectLookup(ToolPayload):
    item_id: str


class ObjectContent(ToolPayload):
    format: ObjectFormat
    data: str
    shape: list[int]


async def read_object(arguments: BaseModel, context: ToolContext) -> ObjectContent:
    lookup = ObjectLookup.model_validate(arguments.model_dump())
    for item in context.observation.private_data + context.observation.public_data:
        if isinstance(item, SpaceItem) and item.item_id == lookup.item_id and isinstance(item.payload, InformationObject):
            return ObjectContent(format=item.payload.format, data=item.payload.data, shape=list(item.payload.shape))
    raise PermissionError("object unavailable")


def object_tools(view: AgentView) -> tuple[ToolDefinition, ...]:
    spaces = [s for s in view.private_data if isinstance(s, TypedSpaceDescription)]
    tools = []
    if any(s.can_read for s in spaces):
        tools.append(ToolDefinition("read_object", "Read one delivered information object by its projection ID.",
                                    ObjectLookup, ObjectContent, read_object))
    if any(not s.trusted_runtime_only and s.write_formats.intersection(get_args(ObjectFormat)) for s in spaces):
        tools.append(ToolDefinition("publish_object", "Publish a typed information object. Text and canonical JSON "
            "are UTF-8; other formats use base64. Dense arrays use little-endian float32 and a shape.",
            PublishObject, ProposedAction, publish_object, effect="simulation"))
    return tuple(tools)
