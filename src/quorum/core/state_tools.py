"""Optional tools for moving agent-selected model representations through projections."""
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from quorum.core.contracts import Proposal
from quorum.core.spaces import ModelStateReference, SpaceItem, SpaceWrite, TypedSpaceDescription
from quorum.core.state_transfer import StateTransfer
from quorum.core.tools import ProposedAction, ToolContext, ToolDefinition, ToolPayload


class Empty(ToolPayload):
    pass


class Methods(ToolPayload):
    representations: dict[str, list[str]]


class Export(ToolPayload):
    source: Literal["observation", "previous_inference"] = "observation"
    representation: str


class Handle(ToolPayload):
    handle: str


class PublishState(Handle):
    space_id: str


class Stage(ToolPayload):
    item_id: str
    method: str


class Staged(ToolPayload):
    staged: bool


def state_tools(transfer: StateTransfer, observation_prompt: Callable[[ToolContext], str]) -> tuple[ToolDefinition, ...]:
    def visible(c: ToolContext) -> tuple[SpaceItem, ...]:
        rooms = {s.space_id: s.read_formats for s in c.observation.private_data if isinstance(s, TypedSpaceDescription)
                 and s.can_read}
        return tuple(v for v in c.observation.private_data + c.observation.public_data
                     if isinstance(v, SpaceItem) and isinstance(v.payload, ModelStateReference)
                     and v.kind in rooms.get(v.space_id, frozenset()))

    async def methods(a: BaseModel, c: ToolContext) -> Methods:
        return Methods(representations={k: list(v) if c.actor_id in transfer.importers else []
                                        for k, v in transfer.model.mechanisms().items()})

    async def export(a: BaseModel, c: ToolContext) -> Handle:
        args = Export.model_validate(a)
        ref = transfer.export(c.actor_id, observation_prompt(c), args.representation, args.source)
        return Handle(handle=ref.handle)

    async def publish(a: BaseModel, c: ToolContext) -> Proposal:
        args = PublishState.model_validate(a)
        ref = transfer.publication(c.actor_id, args.handle)
        if not any(isinstance(s, TypedSpaceDescription) and s.can_write and s.space_id == args.space_id
                   and ref.representation in s.write_formats and ref.size_bytes <= s.max_object_bytes
                   for s in c.observation.private_data):
            raise PermissionError("unavailable")
        return Proposal(kind="space.write", client_action_id="publish_state", payload=SpaceWrite(
            space_id=args.space_id, kind=ref.representation, payload=ref))

    async def stage(a: BaseModel, c: ToolContext) -> Staged:
        args = Stage.model_validate(a)
        transfer.stage(c.actor_id, args.item_id, visible(c), args.method)
        return Staged(staged=True)

    return (ToolDefinition("state_methods", "Find out which kinds of internal model state you can work with and how they can be used.", Empty, Methods,
                           methods, actors=transfer.exporters | transfer.importers),
            ToolDefinition("export_state", "Save part of your model's internal state and get an ID for it. Choose your current observation or a retained previous inference as the source.",
                           Export, Handle, export, effect="local", actors=transfer.exporters),
            ToolDefinition("publish_state", "Share the state you saved by posting its ID in a channel you can write to.", PublishState,
                           ProposedAction, publish, effect="simulation", actors=transfer.exporters),
            ToolDefinition("stage_state", "Select a state you received and how your model should use it the next time it runs.", Stage,
                           Staged, stage, effect="local", actors=transfer.importers))
