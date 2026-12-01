"""Strict configuration shared by all scenario packs."""
import os
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from quorum.core.space_config import InformationSpaceConfig

PositiveInt = Annotated[int, Field(strict=True, gt=0)]
NonnegativeInt = Annotated[int, Field(strict=True, ge=0)]
Identifier = Annotated[str, Field(strict=True, min_length=1, pattern=r"^[A-Za-z0-9_-]+$")]


class StrictConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ModelBudget(StrictConfig):
    max_concurrency: int = Field(default=1, strict=True, ge=1, le=32)
    max_calls: NonnegativeInt = 0
    max_tokens: NonnegativeInt = 0
    timeout_seconds: PositiveInt = 30
    deadline_grace_seconds: NonnegativeInt = 0
    stop_on_error: bool = False
    require_usage: bool = False
    max_retries: int = Field(default=0, strict=True, ge=0, le=5)
    retry_schema_errors: bool = False
    retry_base_seconds: float = Field(default=1.0, ge=0, le=60, allow_inf_nan=False)
    retry_max_seconds: float = Field(default=30.0, ge=0, le=300, allow_inf_nan=False)


class EngineConfig(StrictConfig):
    schema_version: Literal["1"] = "1"
    state_identity: Literal["canonical-v1", "merkle-v1"] = "canonical-v1"
    seed: NonnegativeInt = 1
    start_time_us: NonnegativeInt = 0
    end_time_us: PositiveInt = 30
    decision_interval_us: PositiveInt = 10
    max_events: PositiveInt = 10000
    max_proposals_per_decision: PositiveInt = 4
    max_payload_bytes: PositiveInt = 16384
    recording_path: str = "runs/run"
    model_budget: ModelBudget = Field(default_factory=ModelBudget)
    information_spaces: InformationSpaceConfig | None = None

    @model_validator(mode="after")
    def check_range(self) -> Self:
        if self.end_time_us <= self.start_time_us:
            raise ValueError("end_time_us must be greater than start_time_us")
        if not self.recording_path.strip():
            raise ValueError("recording_path must not be blank")
        return self


class ActorConfig(StrictConfig):
    actor_id: Identifier
    policy: Identifier
    display_name: str = ""
    description: str = ""
    metadata: dict[str, str] = Field(default_factory=dict)
    latency_us: NonnegativeInt | None = None
    params: dict[str, Any] = Field(default_factory=dict)


class RunConfig(StrictConfig):
    scenario: Identifier
    scenario_params: dict[str, Any] = Field(default_factory=dict)
    run_id: Identifier = "run"
    display_name: str = ""
    description: str = ""
    episode_id: str = "episode"
    engine: EngineConfig
    actors: list[ActorConfig]

    @model_validator(mode="after")
    def unique_actors(self) -> Self:
        ids = [a.actor_id for a in self.actors]
        if len(ids) != len(set(ids)):
            raise ValueError("actor IDs must be unique")
        return self


class UniqueKeyLoader(yaml.SafeLoader):
    """Reject YAML duplicate keys instead of silently replacing a setting."""


def unique_mapping(loader: UniqueKeyLoader, node: yaml.MappingNode) -> dict[str, object]:
    result: dict[str, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str):
            raise ValueError("configuration mapping keys must be strings")
        if key in result:
            raise ValueError(f"duplicate configuration key: {key}")
        result[key] = loader.construct_object(value_node)
    return result


UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping
)


def load_config(path: Path) -> RunConfig:
    return RunConfig.model_validate(yaml.load(path.read_text(encoding="utf-8-sig"), UniqueKeyLoader))


def check_output(path: Path) -> None:
    if os.path.lexists(path):
        raise ValueError(f"output path already exists: {path}")
