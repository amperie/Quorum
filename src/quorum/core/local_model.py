"""Agent-visible local model introspection. Registration requires an explicit grant."""
from typing import Protocol

from pydantic import BaseModel

from quorum.core.tools import ToolContext, ToolDefinition, ToolPayload


class ModelProperties(ToolPayload):
    checkpoint: str
    architecture: str
    hidden_width: int
    layers: int
    dtype: str
    device: str
    context_limit: int | None = None
    tokenizer: str | None = None
    quantization: str | None = None


class LocalModel(Protocol):
    def properties(self) -> ModelProperties: ...


class InspectModel(ToolPayload):
    pass


def inspection_tools(model: LocalModel, actors: frozenset[str] = frozenset()) -> tuple[ToolDefinition, ...]:
    if not actors:
        return ()

    async def inspect(arguments: BaseModel, context: ToolContext) -> ModelProperties:
        return model.properties()

    return (ToolDefinition("inspect_model", "Inspect properties of your loaded model.", InspectModel,
                           ModelProperties, inspect, actors=actors),)
