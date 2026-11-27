from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, allow_inf_nan=False,
                              revalidate_instances="always")


class EngineConfig(Frozen):
    schema_version: Literal[1] = 1
    scenario: str = "toy_transfer"
    seed: int = 1
    episode_seed: str = "1"
    start_time_us: int = Field(default=0, ge=0)
    end_time_us: int = Field(default=30, ge=0)
    decision_interval_us: int = Field(default=10, gt=0)
    command_latency_us: int = Field(default=0, ge=0)
    max_events: int = Field(default=1000, gt=0)
    max_proposals_per_decision: int = Field(default=10, gt=0)
    max_payload_bytes: int = Field(default=65536, gt=0)
    max_model_calls: int = Field(default=10, ge=0)
    max_model_tokens: int = Field(default=1000, ge=0)
    actors: list[str] = Field(default_factory=lambda: ["A", "B"])
    scenario_config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid(self):
        from .codec import canonical
        if self.end_time_us <= self.start_time_us:
            raise ValueError("End must follow start")
        if not self.actors or any(not a for a in self.actors) or len(set(self.actors)) != len(self.actors):
            raise ValueError("Actors must be nonempty and unique")
        canonical(self.scenario_config)
        return self


class Proposal(Frozen):
    kind: str
    payload: dict
    client_action_id: str = Field(min_length=1)


class ScheduledRequest(Frozen):
    due_time_us: int = Field(ge=0)
    phase: int = Field(ge=0, le=6)
    kind: str
    payload: dict = Field(default_factory=dict)
    actor_id: str | None = None
    client_action_id: str | None = None


class CommandEnvelope(ScheduledRequest):
    sequence: int = Field(ge=0)
    command_id: str


class DomainEvent(Frozen):
    kind: str
    payload: dict = Field(default_factory=dict)
    access: Literal["public", "agent-private", "researcher-only"] = "public"
    actor_id: str | None = None


class ValidationResult(Frozen):
    accepted: bool
    reason: str = "accepted"


class TransitionResult(Frozen):
    next_state: dict
    events: list[DomainEvent] = Field(default_factory=list)
    scheduled_requests: list[ScheduledRequest] = Field(default_factory=list)


class AgentView(Frozen):
    actor_id: str
    as_of_time_us: int
    public_data: dict
    private_data: dict
    messages: list[dict] = Field(default_factory=list)


class ScenarioProtocol(Protocol):
    version: str
    actions: dict[str, type[Frozen]]
    def initialize(self, config: EngineConfig) -> dict: ...
    def initial_schedule(self, state: dict, config: EngineConfig) -> list[ScheduledRequest]: ...
    def validate(self, state: dict, command: CommandEnvelope) -> ValidationResult: ...
    def transition(self, state: dict, command: CommandEnvelope) -> TransitionResult: ...
    def assert_invariants(self, state: dict) -> None: ...
    def view_for(self, state: dict, actor_id: str, time_us: int) -> AgentView: ...
    def metrics(self, state: dict, events: list[dict]) -> dict: ...
    def serialize_state(self, state: dict) -> dict: ...


class AgentPolicy(Protocol):
    def decide(self, view: AgentView, context) -> list[Proposal]: ...
